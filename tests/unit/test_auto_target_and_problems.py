"""`fixos auto`: target-met skips are explained, problems are listed, journal vacuum never prompts."""

from __future__ import annotations

import json
import shutil
from collections import namedtuple
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from fixos.agent.autonomous_session import PROBLEMS_SHOWN, AgentReport
from fixos.cli import _cleanup_space as space
from fixos.cli.main import cli
from fixos.config import FixOsConfig

Usage = namedtuple("Usage", "total used free")


def _no_llm_config() -> FixOsConfig:
    return FixOsConfig(
        provider="gemini", api_key="", model="gemini-2.5-flash",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        gemini_transport="native", agent_mode="autonomous", session_timeout=30,
        show_anonymized_data=False, enable_web_search=False,
    )


def test_summary_lists_problem_titles_and_truncates():
    report = AgentReport(problems_found=[f"problem {i}" for i in range(PROBLEMS_SHOWN + 3)])
    text = report.summary()
    assert "Wykryte problemy: 13" in text
    assert "    - problem 0" in text and f"    - problem {PROBLEMS_SHOWN - 1}" in text
    assert f"problem {PROBLEMS_SHOWN}" not in text
    assert "… i 3 kolejnych" in text


def test_summary_without_problems_has_no_list():
    assert "Wykryte problemy:\n" not in AgentReport().summary()


@pytest.mark.parametrize("text,expected", [
    ("500M", 500 * 1024**2), ("392.6M", int(392.6 * 1024**2)), ("1G", 1024**3),
    ("12K", 12 * 1024), ("7", 7), ("abc", None), ("", None),
])
def test_size_bytes(text, expected):
    assert space._size_bytes(text) == expected


def test_journal_usage_parses_journalctl_report():
    report = "Archived and active journals take up 392.6M in the file system."
    assert space._journal_usage_bytes(report) == int(392.6 * 1024**2)
    assert space._journal_usage_bytes("unexpected") is None


def _journal(monkeypatch, usage_text):
    calls = []

    def fake_run(command, timeout=None):
        calls.append(command)
        if command[:2] == ["journalctl", "--disk-usage"]:
            return SimpleNamespace(returncode=0, stdout=usage_text, stderr="")
        return SimpleNamespace(returncode=0, stdout="Vacuuming done", stderr="")

    monkeypatch.setattr(space, "_run_cmd", fake_run)
    return calls


def test_journal_below_target_is_not_vacuumed(monkeypatch):
    calls = _journal(monkeypatch, "Archived and active journals take up 392.6M in the file system.")
    space._cleanup_journal(json_output=False, dry_run=False, list_only=False, yes=True)
    assert calls == [["journalctl", "--disk-usage"]]


def test_unattended_vacuum_uses_non_interactive_sudo(monkeypatch):
    calls = _journal(monkeypatch, "Archived and active journals take up 3.1G in the file system.")
    space._cleanup_journal(json_output=False, dry_run=False, list_only=False, yes=True)
    assert calls[-1] == ["sudo", "-n", "journalctl", "--vacuum-size=500M"]


def _auto(monkeypatch, free_bytes, problems):
    monkeypatch.setattr("fixos.config.FixOsConfig.load", classmethod(lambda cls, **kw: _no_llm_config()))
    monkeypatch.setattr("fixos.diagnostics.quick_snapshot.collect_quick_snapshot",
                        lambda: {"cpu_percent": 5.0, "memory_percent": 30.0})
    # Every cleanup stage is stubbed below, so only reported free space matters.
    monkeypatch.setattr(shutil, "disk_usage", lambda path: Usage(10**12, 0, free_bytes))
    monkeypatch.setattr("fixos.cli.quick_cmd.render_quick_snapshot", lambda *a, **k: None)
    monkeypatch.setattr("fixos.cli._auto_cleanup.preview_disk_candidates",
                        lambda: {"removable": [], "protected_active": []})
    stages = []
    for name in ("_cleanup_tmp", "_cleanup_user_cache", "_cleanup_jetbrains", "_cleanup_build_caches",
                 "_cleanup_snap_old", "_cleanup_journal", "_cleanup_trash", "_cleanup_thumbnails"):
        monkeypatch.setattr(f"fixos.cli._cleanup_space.{name}", lambda *a, _n=name, **k: stages.append(_n))
    monkeypatch.setattr("fixos.cli._auto_cleanup.cleanup_additional_caches", lambda **k: stages.append("additional"))
    monkeypatch.setattr("fixos.cli._auto_cleanup.cleanup_docker_builder", lambda **k: stages.append("docker"))
    monkeypatch.setattr("fixos.cli.fix_cmd.run_autonomous_session",
                        lambda **kw: SimpleNamespace(fixes_applied=[], problems_found=list(problems)))
    return stages


def test_real_run_with_target_met_reports_skip_and_problems(monkeypatch):
    stages = _auto(monkeypatch, free_bytes=50 * 1024**3, problems=["Swap usage high", "Unit failed"])
    result = CliRunner().invoke(cli, ["auto", "--json", "--no-banner", "--free-gb", "10"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["steps_executed"] == [] and stages == []
    assert payload["cleanup_skipped_reason"] == "target_met"
    assert payload["problems"] == ["Swap usage high", "Unit failed"]
    assert payload["problems_found"] == 2


@pytest.mark.parametrize("as_json", [False, True])
def test_target_met_can_leave_disk_pressure_without_reclaim(monkeypatch, as_json):
    gib = 1024**3
    stages = _auto(monkeypatch, free_bytes=31 * gib, problems=[])
    root_usage = iter([
        Usage(1900 * gib, 1869 * gib, 31 * gib),
        Usage(1900 * gib, 1868 * gib, 32 * gib),
    ])
    monkeypatch.setattr(
        shutil, "disk_usage",
        lambda path: next(root_usage) if path == "/" else Usage(64 * gib, 0, 64 * gib),
    )

    triage_calls = []
    triage = {"open_deleted_files": 2, "open_deleted_allocated_bytes": gib}

    def collect_triage():
        triage_calls.append(True)
        return triage

    monkeypatch.setattr("fixos.cli._auto_cleanup.collect_unresolved_pressure_triage", collect_triage)
    args = ["auto", "--no-banner", "--free-gb", "20", "--max-fixes", "0", "--triage-on-pressure"]
    if as_json:
        args.append("--json")
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 0, result.output
    assert stages == []
    assert triage_calls == [True]
    if as_json:
        payload = json.loads(result.stdout)
        assert payload["status"] == "disk_pressure_remaining"
        assert payload["goal_reached"]
        assert payload["cleanup_skipped_reason"] == "target_met"
        assert payload["unresolved_pressure_triage"] == triage
        assert payload["disk_free_after_bytes"] - payload["disk_free_before_bytes"] == gib
        assert payload["disk_freed_bytes"] == payload["root_freed_bytes"] == 0
    else:
        assert "Zapełnienie / nadal wynosi co najmniej 95%" in result.output
        assert "Otwarte usunięte pliki: 2" in result.output
        assert "Odzyskane miejsce: 0.0 B" in result.output


def test_dry_run_with_target_met_warns_that_real_run_skips(monkeypatch):
    _auto(monkeypatch, free_bytes=50 * 1024**3, problems=[])
    result = CliRunner().invoke(cli, ["auto", "--dry-run", "--no-banner", "--free-gb", "10"])
    assert result.exit_code == 0, result.output
    assert "prawdziwe uruchomienie je pominie" in result.output


def test_target_not_met_runs_stages_without_skip_reason(monkeypatch):
    stages = _auto(monkeypatch, free_bytes=1 * 1024**3, problems=[])
    result = CliRunner().invoke(cli, ["auto", "--json", "--no-banner", "--free-gb", "10"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["cleanup_skipped_reason"] is None
    assert "tmp" in payload["steps_executed"] and stages


@pytest.mark.parametrize(
    ("total_gb", "free_gb", "skipped"),
    [
        (100, 11, True),
        (100, 9, False),
        (1900, 31, False),
        (1900, 51, False),
        (1900, 94, False),
        (1900, 95, False),
        (1900, 96, True),
        (8000, 51, False),
        (8000, 399, False),
        (8000, 401, True),
    ],
)
def test_default_target_scales_with_the_disk(monkeypatch, total_gb, free_gb, skipped):
    gib = 1024**3
    stages = _auto(monkeypatch, free_bytes=free_gb * gib, problems=[])
    usage = Usage(total_gb * gib, (total_gb - free_gb) * gib, free_gb * gib)
    monkeypatch.setattr(shutil, "disk_usage", lambda _path: usage)
    result = CliRunner().invoke(cli, ["auto", "--json", "--no-banner"])
    assert result.exit_code == 0, result.output
    assert (json.loads(result.stdout)["cleanup_skipped_reason"] == "target_met") is skipped
    assert bool(stages) is not skipped


@pytest.mark.parametrize("free_gb", [51, 95])
def test_default_auto_never_skips_while_emitting_critical_disk_pressure_warning(monkeypatch, free_gb):
    gib = 1024**3
    stages = _auto(monkeypatch, free_bytes=free_gb * gib, problems=[])
    usage = Usage(1900 * gib, (1900 - free_gb) * gib, free_gb * gib)
    monkeypatch.setattr(shutil, "disk_usage", lambda _path: usage)
    result = CliRunner().invoke(cli, ["auto", "--json", "--no-banner"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert stages
    assert payload["cleanup_skipped_reason"] is None
    assert payload["target_free_bytes"] == 95 * gib


def test_default_free_target_gb_aligns_with_hostguard_five_percent_floor(monkeypatch):
    from fixos.cli._cleanup_free_target import default_free_target_gb

    gib = 1024**3
    assert default_free_target_gb(total_disk_bytes=100 * gib) == pytest.approx(10.0)
    assert default_free_target_gb(total_disk_bytes=1900 * gib) == pytest.approx(95.0)
    assert default_free_target_gb(total_disk_bytes=2012 * gib) == pytest.approx(100.6)
    assert default_free_target_gb(total_disk_bytes=8000 * gib) == pytest.approx(400.0)
    assert default_free_target_gb(total_disk_bytes=0) == pytest.approx(10.0)

    def _boom(_path):
        raise OSError("stat failed")

    monkeypatch.setattr(shutil, "disk_usage", _boom)
    assert default_free_target_gb("/") == pytest.approx(10.0)


def test_cleanup_free_gb_defaults_to_hostguard_five_percent_floor(monkeypatch):
    from fixos.cli import cleanup_cmd

    gib = 1024**3
    monkeypatch.setattr(shutil, "disk_usage", lambda _path: Usage(2012 * gib, 1950 * gib, 62 * gib))
    captured = {}

    def fake_mode(goal_gb, threshold_mb, json_output, dry_run, days):
        captured.update(goal_gb=goal_gb, dry_run=dry_run)

    monkeypatch.setattr(cleanup_cmd, "_run_free_target_mode", fake_mode)
    runner = CliRunner()

    result = runner.invoke(cleanup_cmd.cleanup_services, ["--free-gb", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert captured["goal_gb"] == pytest.approx(100.6)
    assert captured["dry_run"] is True

    result_explicit = runner.invoke(cleanup_cmd.cleanup_services, ["--free-gb", "12", "--dry-run"])
    assert result_explicit.exit_code == 0, result_explicit.output
    assert captured["goal_gb"] == pytest.approx(12.0)

    result_negative = runner.invoke(cleanup_cmd.cleanup_services, ["--free-gb", "-5"])
    assert result_negative.exit_code != 0
