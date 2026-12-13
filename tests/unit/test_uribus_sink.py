"""fixos publishes its pressure verdict to the loopback UriBus (advisory only)."""

from __future__ import annotations

from fixos.uribus_sink import (
    build_snapshot_eval_arguments,
    emit_snapshot_to_uribus,
    resolve_uribus_url,
)


def _snapshot(*alerts):
    return {
        "generated_at": "2026-12-11T16:00:00+01:00",
        "duration_ms": 4200.0,
        "alerts": list(alerts),
    }


def test_critical_commit_alert_becomes_a_memory_pressure_evaluation():
    args = build_snapshot_eval_arguments(
        _snapshot(
            {"resource": "disk", "severity": "warning", "message": "disk"},
            {"resource": "commit", "severity": "critical", "message": "commit 177%"},
        )
    )
    assert args["reason_code"] == "FIXOS_COMMIT_CRITICAL"
    assert args["outcome"] == "failed"
    assert args["state_clean"] is False
    assert args["failure_class"] == "transient_infra"
    assert args["target_urn"].startswith("urn:fixos:host:")
    assert "resources=commit,disk" in args["detail"]


def test_warning_only_is_a_clean_outcome_with_the_resource_named():
    args = build_snapshot_eval_arguments(_snapshot({"resource": "swap", "severity": "warning"}))
    assert args["reason_code"] == "FIXOS_SWAP_WARNING"
    assert args["outcome"] == "succeeded"
    assert args["state_clean"] is True
    assert "failure_class" not in args


def test_no_alerts_is_fixos_clean():
    args = build_snapshot_eval_arguments(_snapshot())
    assert args["reason_code"] == "FIXOS_CLEAN"
    assert args["outcome"] == "succeeded"


def test_emission_is_opt_in_and_never_raises():
    assert resolve_uribus_url(None, environ={}) is None
    assert resolve_uribus_url(None, environ={"FIXOS_EMIT_URIBUS": "1"}) == "http://127.0.0.1:18799"
    assert resolve_uribus_url(None, environ={"FIXOS_URIBUS_URL": "http://127.0.0.1:18800"}) == "http://127.0.0.1:18800"
    assert emit_snapshot_to_uribus(_snapshot(), environ={}) == {"enabled": False, "sent": False}


def test_unreachable_bus_fails_open():
    result = emit_snapshot_to_uribus(
        _snapshot({"resource": "commit", "severity": "critical"}),
        uribus_url="http://127.0.0.1:1",
        timeout_seconds=0.5,
    )
    assert result["enabled"] is True
    assert result["sent"] is False
    assert result["error_code"] in {"URIBUS_UNREACHABLE", "HTTP_502"}
