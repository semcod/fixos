"""The local ask pilot can select only a fixed diagnostic CLI projection."""

import subprocess
import sys
from unittest.mock import Mock

import pytest
import yaml
from click.testing import CliRunner

from fixos.cli import ask_cmd, ask_profile
from fixos.nl_router import route_nl_to_uri

PROJECTION = ask_cmd._READ_URI_CLI_PROJECTION


def invoke(*args):
    result = CliRunner().invoke(ask_cmd.ask, list(args))
    assert result.exit_code == 0, result.exception
    return yaml.safe_load(result.output)


def forbid(*args, **kwargs):
    pytest.fail("unexpected dispatch, configuration load or inference")


@pytest.fixture
def local_only(monkeypatch):
    monkeypatch.setattr("fixos.config.FixOsConfig.load", forbid)
    monkeypatch.setattr(ask_cmd, "_execute_with_llm", forbid)
    monkeypatch.setattr(ask_cmd.subprocess, "run", forbid)


def test_native_without_optional_api(monkeypatch):
    monkeypatch.setattr(ask_profile, "_library", lambda: None)
    monkeypatch.setattr("fixos.config.FixOsConfig.load", lambda: None)
    output = invoke("show disk usage", "--dry-run")
    assert output["source"] == "heuristics"
    assert output["command"] == "fixos scan --disc"


def test_real_lexicon_and_preview(local_only):
    pytest.importorskip("apifit")
    rows = ask_profile.profile(PROJECTION)["endpoints"]
    assert len(rows) == 8
    for row in rows:
        assert row["effects"] == ["read"] and row["readOnly"] is True
        assert [i["lang"] for i in row["nlIntents"]] == ["pl", "en"]
        for intent in row["nlIntents"]:
            prompt = intent["phrases"][0] + "?"
            output = invoke(prompt, "--dry-run")
            assert output["source"] == "apifit"
            assert output["status"] == "dry_run"
            uri = output["operation_id"]
            binary, args = PROJECTION[uri]
            assert output["command"] == " ".join([binary, *args])
    assert invoke("Szybka diagnostyka", "--dry-run")["command"] == "fixos quick"


def test_negation_writes_and_ambiguity_never_enter_profile(monkeypatch):
    monkeypatch.setattr(ask_profile, "_library", forbid)
    for prompt in (
        "nie usuwaj cache",
        "wyczyść dysk",
        "auto",
        "show disk usage without deleting",
    ):
        assert ask_profile.resolve(prompt, route_nl_to_uri(prompt), PROJECTION) is None


def test_free_text_remains_native():
    pytest.importorskip("apifit")
    prompt = "show free disk space and cache size"
    assert ask_profile.resolve(prompt, route_nl_to_uri(prompt), PROJECTION) is None


def mock_match(monkeypatch, **changes):
    result = {
        "schema": "apifit/ask/v1",
        "operation": "fixos.diagnostics_quick",
        "argv": ["fixos", "quick"],
        "executed": False,
        "shell": "untrusted",
    }
    result.update(changes)
    monkeypatch.setattr(
        ask_profile, "_library", lambda: (lambda *_: result, ValueError)
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"executed": True},
        {"operation": "fixos.cleanup_auto"},
        {"schema": "other"},
        {"argv": ["fixos", "quick", "--other"]},
        {"argv": ["fixos", "projects"]},
    ],
)
def test_conflict_blocks_native_fallback(local_only, monkeypatch, changes):
    mock_match(monkeypatch, **changes)
    output = invoke("quick snapshot")
    assert output["status"] == "blocked"
    assert output["reason"] == "profile_conflict"


def test_only_host_argv_is_dispatched(local_only, monkeypatch):
    mock_match(monkeypatch)
    run = Mock(return_value=subprocess.CompletedProcess([], 3, "", "test error"))
    monkeypatch.setattr(ask_cmd.subprocess, "run", run)
    output = invoke("quick snapshot")
    run.assert_called_once_with(
        [sys.executable, "-I", "-m", "fixos", "quick"],
        capture_output=True,
        text=True,
        shell=False,
        check=False,
    )
    assert output["status"] == "failed"
    assert output["exit_code"] == 3
