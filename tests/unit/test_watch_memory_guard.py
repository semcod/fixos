"""The watch guard must act on the pressure that actually froze the host.

On 2026-12-11 swap reached 100% while RAM stayed below its threshold. The guard
only remediated critical disk/memory alerts, so it never reacted.
"""

from __future__ import annotations

import pytest

from fixos.watch import WatchDaemon


@pytest.fixture
def daemon(monkeypatch):
    monkeypatch.setattr("fixos.watch.PluginRegistry.discover", lambda self: None)
    calls: list[dict] = []

    def remediate(quick: dict) -> dict:
        calls.append(quick)
        return {"ok": True, "status": "done", "freed_bytes": 0}

    instance = WatchDaemon(auto_remediate=True, remediate_fn=remediate, remediate_cooldown=0)
    instance.calls = calls
    return instance


def _alert(resource: str, severity: str) -> dict:
    return {"resource": resource, "severity": severity, "message": f"{resource} {severity}"}


@pytest.mark.parametrize("resource", ["swap", "commit", "pressure", "memory", "disk"])
def test_critical_pressure_triggers_bounded_remediation(daemon, resource):
    outcome = daemon._maybe_remediate({"alerts": [_alert(resource, "critical")]})
    assert outcome == {"ok": True, "status": "done", "freed_bytes": 0}
    assert len(daemon.calls) == 1


@pytest.mark.parametrize("resource", ["swap", "commit", "pressure"])
def test_warning_pressure_never_triggers_remediation(daemon, resource):
    assert daemon._maybe_remediate({"alerts": [_alert(resource, "warning")]}) is None
    assert daemon.calls == []


def test_cooldown_suppresses_a_second_remediation(monkeypatch):
    monkeypatch.setattr("fixos.watch.PluginRegistry.discover", lambda self: None)
    calls: list[dict] = []

    instance = WatchDaemon(
        auto_remediate=True,
        remediate_fn=lambda quick: calls.append(quick) or {"ok": True, "status": "done"},
        remediate_cooldown=1800,
    )
    assert instance._maybe_remediate({"alerts": [_alert("swap", "critical")]}) is not None
    assert instance._maybe_remediate({"alerts": [_alert("swap", "critical")]}) is None
    assert len(calls) == 1
