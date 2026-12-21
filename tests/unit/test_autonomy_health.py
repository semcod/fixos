"""Unit tests for bounded host autonomy pipeline diagnostics."""

from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from click.testing import CliRunner

from fixos.cli.main import cli
from fixos.diagnostics import autonomy_health
from fixos.plugins.base import Severity
from fixos.watch import WatchDaemon


def _write_sweep_summary(
    state_home: Path,
    *,
    recorded_at: datetime,
    total: int = 12,
    ready: int = 2,
    failing: int = 1,
    stale: list[str] | None = None,
) -> Path:
    sweep_dir = state_home / "willman" / "fleet-pr-sweep"
    sweep_dir.mkdir(parents=True, exist_ok=True)
    summary_path = sweep_dir / "latest-summary.json"
    summary_path.write_text(
        json.dumps(
            {
                "schema": "heyasa.fleet-pr-sweep/v1",
                "status": "ok",
                "recorded_at": recorded_at.isoformat(),
                "total": total,
                "ready": ready,
                "failing": failing,
                "stale_ready_over_24h": stale or [],
            }
        ),
        encoding="utf-8",
    )
    return summary_path


def _write_budget_config(config_home: Path, *, max_load_per_cpu: float = 6.0) -> Path:
    subactor_dir = config_home / "subactor"
    subactor_dir.mkdir(parents=True, exist_ok=True)
    cfg_path = subactor_dir / "shared-host-budget.test.json"
    cfg_path.write_text(
        json.dumps(
            {
                "resource_admission": {
                    "host": {
                        "enabled": True,
                        "max_load_per_cpu": max_load_per_cpu,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    return cfg_path


def test_collect_autonomy_health_ok_and_emits_urtlog(tmp_path: Path, monkeypatch):
    now = datetime(2026, 11, 30, 19, 30, tzinfo=timezone.utc)
    _write_sweep_summary(tmp_path / ".local" / "state", recorded_at=now - timedelta(minutes=15))
    _write_budget_config(tmp_path / ".config", max_load_per_cpu=6.0)

    monkeypatch.setattr(autonomy_health.platform, "system", lambda: "Linux")
    monkeypatch.setattr(autonomy_health.shutil, "which", lambda cmd: "/usr/bin/systemctl")
    monkeypatch.setattr(
        autonomy_health.subprocess,
        "run",
        MagicMock(
            return_value=SimpleNamespace(
                returncode=0,
                stdout="unrelated-desktop.service loaded failed failed Desktop helper\n",
                stderr="",
            )
        ),
    )
    monkeypatch.setattr(os, "getloadavg", lambda: (12.0, 10.0, 8.0), raising=False)
    monkeypatch.setattr(os, "cpu_count", lambda: 8)

    urtlog_dir = tmp_path / "urtlog"
    report = autonomy_health.collect_autonomy_health(
        home=tmp_path,
        now=now,
        emit_urtlog=True,
        urtlog_state_dir=urtlog_dir,
    )

    assert report["schema"] == autonomy_health.AUTONOMY_HEALTH_SCHEMA
    assert report["status"] == "ok"
    assert report["alerts"] == []
    assert report["pr_sweep"]["available"] is True
    assert report["pr_sweep"]["total"] == 12
    assert report["systemd"]["available"] is True
    assert report["systemd"]["failed_units"] == []
    assert report["host_budget"]["configured"] is True
    assert report["host_budget"]["load_per_cpu"] == 1.5
    assert report["host_budget"]["admission_blocked"] is False
    assert report["urtlog_emitted"] is True


def test_collect_autonomy_health_detects_critical_units_stale_prs_and_cpu_budget(
    tmp_path: Path, monkeypatch
):
    now = datetime(2026, 11, 30, 19, 30, tzinfo=timezone.utc)
    _write_sweep_summary(
        tmp_path / ".local" / "state",
        recorded_at=now - timedelta(hours=4),
        total=119,
        ready=4,
        failing=79,
        stale=["if-uri/urirun-reasoner#4 (127h)", "urirun-connectors/urirun-connector-router#1 (221h)"],
    )
    _write_budget_config(tmp_path / ".config", max_load_per_cpu=4.0)

    monkeypatch.setattr(autonomy_health.platform, "system", lambda: "Linux")
    monkeypatch.setattr(autonomy_health.shutil, "which", lambda cmd: "/usr/bin/systemctl")
    monkeypatch.setattr(
        autonomy_health.subprocess,
        "run",
        MagicMock(
            return_value=SimpleNamespace(
                returncode=0,
                stdout=(
                    "heyasa-planfile-watchdog.service loaded failed failed Planfile watchdog\n"
                    "subactor-autonom-user.service loaded failed failed Subactor autonomy\n"
                    "other-service.service loaded failed failed Other\n"
                ),
                stderr="",
            )
        ),
    )
    monkeypatch.setattr(os, "getloadavg", lambda: (32.0, 28.0, 20.0), raising=False)
    monkeypatch.setattr(os, "cpu_count", lambda: 4)

    report = autonomy_health.collect_autonomy_health(
        home=tmp_path,
        now=now,
        emit_urtlog=False,
    )

    assert report["status"] == "critical"
    assert report["systemd"]["failed_units"] == [
        "heyasa-planfile-watchdog.service",
        "subactor-autonom-user.service",
    ]
    assert report["host_budget"]["admission_blocked"] is True
    resources = {alert["resource"] for alert in report["alerts"]}
    assert {
        "autonomy_systemd",
        "autonomy_pr_sweep",
        "autonomy_pr_sweep_age",
        "autonomy_cpu_budget",
    }.issubset(resources)
    assert len(report["recommendations"]) >= 4


def test_collect_autonomy_health_handles_prs_fallback_and_non_linux_or_timeout(
    tmp_path: Path, monkeypatch
):
    sweep_dir = tmp_path / ".local" / "state" / "willman" / "fleet-pr-sweep"
    sweep_dir.mkdir(parents=True)
    (sweep_dir / "prs-20261130T190000Z.json").write_text(
        json.dumps(
            [
                {"repo": "a/b", "number": 1, "class": "READY"},
                {"repo": "a/c", "number": 2, "class": "FAILING"},
            ]
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(autonomy_health.platform, "system", lambda: "Linux")
    monkeypatch.setattr(autonomy_health.shutil, "which", lambda cmd: "/usr/bin/systemctl")
    monkeypatch.setattr(
        autonomy_health.subprocess,
        "run",
        MagicMock(side_effect=subprocess.TimeoutExpired(cmd="systemctl", timeout=2.0)),
    )
    monkeypatch.setattr(os, "getloadavg", lambda: (1.0, 1.0, 1.0), raising=False)
    monkeypatch.setattr(os, "cpu_count", lambda: 4)

    report = autonomy_health.collect_autonomy_health(home=tmp_path, emit_urtlog=False)
    assert report["pr_sweep"]["available"] is True
    assert report["pr_sweep"]["total"] == 2
    assert report["pr_sweep"]["ready"] == 1
    assert report["pr_sweep"]["failing"] == 1
    assert report["systemd"]["available"] is False
    assert report["systemd"]["error"] == "timeout"


def test_watch_daemon_surfaces_deduplicated_autonomy_alerts(monkeypatch, tmp_path: Path):
    urtlog_dir = tmp_path / "urtlog"
    monkeypatch.setenv("FIXOS_URTLOG_STATE_DIR", str(urtlog_dir))
    monkeypatch.setattr(
        "fixos.diagnostics.quick_snapshot.collect_quick_snapshot",
        lambda hours=6: {
            "resources": {
                "disk": {"percent": 20.0},
                "memory": {"percent": 30.0},
                "cpu": {"percent": 10.0},
            },
            "alerts": [],
        },
    )
    monkeypatch.setattr(
        "fixos.diagnostics.autonomy_health.collect_autonomy_health",
        lambda emit_urtlog=False: {
            "status": "critical",
            "alerts": [
                {
                    "resource": "autonomy_systemd",
                    "severity": "critical",
                    "message": "Awaria jednostek systemd autonomii (1): subactor-autonom-user.service.",
                }
            ],
        },
    )
    monkeypatch.setattr("fixos.watch.PluginRegistry.discover", lambda self: None)
    monkeypatch.setattr("fixos.watch.PluginRegistry.run", lambda self, modules=None: [])
    notified: list[str] = []
    monkeypatch.setattr(
        "fixos.watch.WatchDaemon._notify",
        staticmethod(lambda msg: notified.append(msg)),
    )

    daemon = WatchDaemon(
        interval=0,
        alert_on=Severity.WARNING,
        max_iterations=2,
        emit_urtlog=True,
        check_autonomy=True,
    )
    daemon.run()

    # De-duplicated across both iterations -> only 1 alert notification emitted
    assert len(notified) == 1
    assert "subactor-autonom-user.service" in notified[0]


def test_cli_quick_autonomy_flag_json(monkeypatch):
    monkeypatch.setattr(
        "fixos.diagnostics.quick_snapshot.collect_quick_snapshot",
        lambda **kwargs: {
            "$schema": "fixos-quick-snapshot-v1",
            "generated_at": "2026-11-30T19:30:00+00:00",
            "duration_ms": 15,
            "mode": "heuristic-local",
            "context": {"distribution": "Test Linux", "profile": "developer", "tech_stack": ["python"]},
            "resources": {"cpu": {"percent": 5}, "memory": {"percent": 10}, "disk": {"percent": 15, "free_bytes": 10**9}, "top_processes": []},
            "safe_reclaim": {"estimated_max_bytes": 0, "measurement_complete": True, "items": []},
            "review": [],
            "growth": {"status": "baseline_created", "message": "ok"},
            "alerts": [],
        },
    )
    monkeypatch.setattr(
        "fixos.diagnostics.autonomy_health.collect_autonomy_health",
        lambda: {"schema": autonomy_health.AUTONOMY_HEALTH_SCHEMA, "status": "ok", "alerts": []},
    )

    res = CliRunner().invoke(cli, ["quick", "--autonomy", "--no-save", "--json"])
    assert res.exit_code == 0, res.output
    payload = json.loads(res.output)
    assert payload["autonomy"]["schema"] == autonomy_health.AUTONOMY_HEALTH_SCHEMA
    assert payload["autonomy"]["status"] == "ok"


def test_restart_loop_units_detected_across_user_and_system_scope(
    tmp_path: Path, monkeypatch
):
    now = datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc)
    _write_budget_config(tmp_path / ".config", max_load_per_cpu=6.0)

    def _fake_run(cmd, **_kwargs):
        args = list(cmd)[1:]
        if "--state=failed" in args:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if "show" in args and "--user" in args:
            return SimpleNamespace(
                returncode=0,
                stdout=(
                    "Id=willman-hub.service\n"
                    "NRestarts=97\n"
                    "ActiveState=activating\n"
                    "SubState=auto-restart\n"
                    "\n"
                    "Id=unrelated-print.service\n"
                    "NRestarts=500\n"
                    "ActiveState=activating\n"
                    "SubState=auto-restart\n"
                    "\n"
                    "Id=stable.service\n"
                    "NRestarts=0\n"
                    "ActiveState=active\n"
                    "SubState=running\n"
                ),
                stderr="",
            )
        if "show" in args:
            return SimpleNamespace(
                returncode=0,
                stdout=(
                    "Id=subactor-supervisor.service\n"
                    "NRestarts=116\n"
                    "ActiveState=activating\n"
                    "SubState=auto-restart\n"
                ),
                stderr="",
            )
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(autonomy_health.platform, "system", lambda: "Linux")
    monkeypatch.setattr(autonomy_health.shutil, "which", lambda cmd: "/usr/bin/systemctl")
    monkeypatch.setattr(autonomy_health.subprocess, "run", _fake_run)
    monkeypatch.setattr(os, "getloadavg", lambda: (4.0, 3.0, 2.0), raising=False)
    monkeypatch.setattr(os, "cpu_count", lambda: 8)

    report = autonomy_health.collect_autonomy_health(
        home=tmp_path, now=now, emit_urtlog=False
    )

    loops = report["systemd"]["restart_loops"]
    assert [item["unit"] for item in loops] == [
        "subactor-supervisor.service",
        "willman-hub.service",
    ]
    assert loops[0]["scope"] == "system"
    assert loops[1]["scope"] == "user"
    assert [item["restarts"] for item in loops] == [116, 97]
    assert report["status"] == "critical"
    alert = next(
        item
        for item in report["alerts"]
        if item["resource"] == "autonomy_restart_loop"
    )
    assert "willman-hub.service" in alert["message"]
    assert any("subactor-supervisor.service" in hint for hint in report["recommendations"])
