"""Tests for the URI flow engine, its registry binding and `fixos flow`."""

from __future__ import annotations

import json

import pytest
import yaml
from click.testing import CliRunner

from fixos import uriflow
from fixos.cli.flow_cmd import _RENDERERS, flow
from fixos.mcp_server import mcp_tools_list, task_execute
from fixos.poa_registry import CANONICAL_OPERATIONS, verify_capability_parity


def _document(*steps, flow_id="demo"):
    return {"flow": {"id": flow_id}, "do": list(steps)}


@pytest.fixture
def calls(monkeypatch):
    """Replace every handler; `calls` records the order, `calls.results` the answers."""

    class Calls(list):
        results: dict = {}

    log = Calls()

    def call(uri, params, prior=None):
        log.append((uri, dict(params), sorted(prior or {})))
        result = log.results.get(uri, {"count": 1, "removed": 1})
        if isinstance(result, Exception):
            raise result
        return result

    log.results = {}
    monkeypatch.setattr(uriflow, "call_operation", call)
    return log


def test_every_handler_is_registered_and_rendered():
    specs = {spec.process_uri: spec for spec in CANONICAL_OPERATIONS}
    assert set(uriflow.HANDLERS) <= set(specs)
    assert set(_RENDERERS) == set(uriflow.HANDLERS)
    verify_capability_parity()
    # Only the removal changes anything, and MCP clients cannot call it.
    mutating = [uri for uri in uriflow.HANDLERS if specs[uri].effect == "mutating"]
    assert mutating == ["fixos://storage/apply"]
    assert not specs["fixos://storage/apply"].available
    assert "fixos://storage/apply" not in json.dumps(mcp_tools_list())
    with pytest.raises(ValueError, match="OPERATION_UNAVAILABLE"):
        task_execute("fixos://storage/apply", {})


def test_builtin_flows_are_valid():
    flows = uriflow.builtin_flows()
    assert set(flows) == {"memory", "storage"}
    assert [s.id for s in flows["storage"].steps] == [
        "observe", "consumers", "classify", "plan", "apply", "verify",
    ]


def test_builtin_files_declare_what_uri2flow_requires():
    folder = uriflow.resources.files("fixos").joinpath("flows")
    for item in folder.iterdir():
        for step in yaml.safe_load(item.read_text(encoding="utf-8"))["do"]:
            assert step["operation"] and step["kind"] in ("query", "command")


def test_steps_follow_each_other_by_default():
    parsed = uriflow.parse_flow(
        _document("fixos://storage/observe", {"fixos://memory/consumers": {"limit": 3}})
    )
    assert parsed.steps[1].after == ("storage_observe",)
    assert parsed.steps[1].params == {"limit": 3}


@pytest.mark.parametrize(
    "document",
    [
        None,
        {"flow": {}},
        {"flow": {}, "do": []},
        _document("shell://rm"),
        _document("fixos://cleanup/auto"),  # registered, but not a flow step
        _document({"id": "a"}),
        _document({"uri": "fixos://storage/observe", "command": "rm"}),
        _document({"uri": "fixos://storage/observe", "with": {"unknown": 1}}),
        _document({"uri": "fixos://storage/observe", "with": []}),
        _document({"uri": "fixos://storage/apply", "kind": "query"}),
        _document({"uri": "fixos://storage/observe", "operation": "storage_plan"}),
        _document({"uri": "fixos://storage/observe", "after": "later"}),
        _document({"uri": "fixos://storage/observe", "if": "__import__('os')"}),
        _document({"uri": "fixos://storage/observe", "if": "missing.count > 0"}),
        _document("fixos://storage/observe", "fixos://storage/observe"),
        _document({"uri": "fixos://storage/observe", "id": "Bad id"}),
    ],
)
def test_invalid_flows_are_rejected(document):
    with pytest.raises(uriflow.FlowError):
        uriflow.parse_flow(document)


def test_mutating_step_needs_apply_and_confirmation(calls):
    storage = uriflow.builtin_flows()["storage"]

    def status(**options):
        calls.clear()
        report = uriflow.run_flow(storage, **options)
        return report, {r["id"]: r for r in report["steps"]}

    report, steps = status()
    assert steps["apply"]["reason"] == "apply-not-requested"
    assert steps["verify"]["reason"] == "dependency-not-completed"
    assert not report["applied"]

    report, steps = status(apply=True)  # nobody confirmed
    assert steps["apply"]["reason"] == "not-confirmed"

    report, steps = status(apply=True, confirm=lambda step, results: results["plan"]["count"] == 1)
    assert report["applied"] and report["status"] == "completed"
    assert [uri for uri, _, _ in calls][-2:] == ["fixos://storage/apply", "fixos://storage/verify"]
    assert calls[-1][2] == sorted(uri for uri, _, _ in calls[:-1])


def test_empty_plan_asks_nothing(calls):
    calls.results = {"fixos://storage/plan": {"count": 0}}
    report = uriflow.run_flow(
        uriflow.builtin_flows()["storage"], apply=True, confirm=lambda *_: pytest.fail("asked")
    )
    assert report["steps"][4]["reason"] == "condition-false"


def test_failed_step_stops_the_steps_that_need_it(calls):
    calls.results = {"fixos://storage/classify": OSError("gone")}
    report = uriflow.run_flow(
        uriflow.builtin_flows()["storage"], apply=True, confirm=lambda *_: True
    )
    assert report["status"] == "failed"
    assert [r["status"] for r in report["steps"]] == ["completed", "completed", "failed"] + ["skipped"] * 3


def test_overrides_reach_only_steps_that_declare_them(calls):
    storage = uriflow.builtin_flows()["storage"]
    uriflow.run_flow(storage, overrides={"path": "/tmp", "sample_seconds": 0})
    assert calls[0][1] == {"path": "/tmp", "sample_seconds": 0}
    assert calls[1][1] == {"path": "/tmp"}
    for bad in ({"nothing": 1}, {"path": 5}):
        with pytest.raises(uriflow.FlowError):
            uriflow.run_flow(storage, overrides=bad)


def test_digest_changes_with_the_steps():
    one = uriflow.parse_flow(_document("fixos://storage/observe"))
    two = uriflow.parse_flow(_document({"fixos://storage/observe": {"sample_seconds": 0}}))
    assert one.digest != two.digest


def test_cli_runs_a_flow_file_and_rejects_bad_input(tmp_path, calls):
    calls.results = {"fixos://memory/advise": {"advice": [], "count": 0}}
    path = tmp_path / "mine.uri.flow.yaml"
    path.write_text("flow: {id: mine}\ndo:\n  - fixos://memory/advise\n", encoding="utf-8")
    runner = CliRunner()

    shown = runner.invoke(flow, ["run", str(path)])
    assert shown.exit_code == 0 and "Nie znaleziono bezpiecznego" in shown.output
    report = json.loads(runner.invoke(flow, ["run", str(path), "--json"]).output)
    assert report["flow"] == "mine" and report["steps"][0]["resource_urn"].startswith("urn:uuid:")

    path.write_text("do: [", encoding="utf-8")
    assert runner.invoke(flow, ["run", str(path)]).exit_code == 1
    assert runner.invoke(flow, ["run", "missing"]).exit_code == 1
    assert runner.invoke(flow, ["run", "storage", "--yes"]).exit_code == 2
    assert runner.invoke(flow, ["run", "storage", "--apply", "--json"]).exit_code == 2
    assert "wymaga --apply" in runner.invoke(flow, ["list"]).output
