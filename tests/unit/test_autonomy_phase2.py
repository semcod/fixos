"""Unit tests for Phase 2 autonomy hardening: native canary, watch auto-remediate, state retention escalation."""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from click.testing import CliRunner

from fixos.cli._auto_cleanup import collect_unresolved_pressure_triage
from fixos.cli.main import cli
from fixos.diagnostics.native_scan import run_native_scanner_canary
from fixos.plugins.base import Severity
from fixos.watch import WatchDaemon


def _read_emitted_actions(urtlog_dir: Path) -> set[str]:
    actions: set[str] = set()
    for name in ("events.jsonl", "fixos-events.jsonl"):
        candidate = urtlog_dir / name
        if not candidate.is_file():
            continue
        for line in candidate.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            action = item.get("action") or (item.get("metadata") or {}).get("action")
            if isinstance(action, str) and action:
                actions.add(action)
    return actions


def _write_fake_native_binary(path: Path, *, include_large_files: bool) -> Path:
    cmds = '["measure", "batch-measure", "scan-dir", "discover"' + (
        ', "large-files"]' if include_large_files else "]"
    )
    script = f"""#!/usr/bin/env python3
import json
import os
import sys

cmd = sys.argv[1] if len(sys.argv) > 1 else ""
if cmd == "capabilities":
    print(json.dumps({{
        "protocol": "fixos-scan/v1",
        "version": "0.2.0-test",
        "commands": {cmds},
    }}))
    raise SystemExit(0)

if cmd == "large-files":
    min_bytes = int(sys.argv[2])
    limit = int(sys.argv[3])
    roots = sys.argv[6:]
    files = []
    entries = 0
    for root in roots:
        for dirpath, _dirnames, filenames in os.walk(root, followlinks=False):
            for fname in filenames:
                entries += 1
                fpath = os.path.join(dirpath, fname)
                st = os.lstat(fpath)
                if st.st_size > min_bytes:
                    files.append({{
                        "path": fpath,
                        "non_utf8": False,
                        "logical_bytes": st.st_size,
                        "allocated_bytes": st.st_blocks * 512,
                        "device": st.st_dev,
                        "inode": st.st_ino,
                        "nlink": st.st_nlink,
                        "uid": st.st_uid,
                        "mtime_ns": st.st_mtime_ns,
                        "observed_paths": [fpath],
                    }})
    files.sort(key=lambda item: (-item["logical_bytes"], item["path"]))
    print(json.dumps({{
        "protocol": "fixos-scan/v1",
        "version": "0.2.0-test",
        "status": "complete",
        "complete": True,
        "budget_exhausted": False,
        "entries_scanned": entries,
        "large_paths": len(files),
        "unique_large_files": len(files),
        "hardlink_paths_deduplicated": 0,
        "symlinks_skipped": 0,
        "mounts_skipped": 0,
        "pseudo_filesystems_skipped": 0,
        "errors": 0,
        "error_samples": [],
        "files": files[:limit],
    }}))
    raise SystemExit(0)

raise SystemExit(2)
"""
    path.write_text(script, encoding="utf-8")
    path.chmod(0o755)
    return path


def test_native_scanner_canary_verifies_parity_and_rollback(tmp_path: Path, monkeypatch):
    scan_dir = tmp_path / "data"
    scan_dir.mkdir()
    big_file = scan_dir / "dump.bin"
    big_file.write_bytes(b"x" * 2048)

    urtlog_dir = tmp_path / "urtlog"
    monkeypatch.setenv("FIXOS_URTLOG_STATE_DIR", str(urtlog_dir))
    monkeypatch.delenv("FIXOS_NATIVE", raising=False)

    fake_v2 = _write_fake_native_binary(tmp_path / "fixos-native-v2", include_large_files=True)
    result = run_native_scanner_canary([scan_dir], executable=fake_v2, min_bytes=1024, limit=10)
    assert result["schema"] == "fixos.native-scanner-canary/v1"
    assert result["ok"] is True
    assert result["parity_matched"] is True
    assert result["rollback_verified"] is True
    assert result["fallback_reason"] is None
    assert len(result["binary_sha256"]) == 64
    assert result["native_scan"]["backend"] == "fixos-native"

    # CLI --verify-native JSON output with env override
    monkeypatch.setenv("FIXOS_NATIVE_BIN", str(fake_v2))
    cli_res = CliRunner().invoke(
        cli, ["storage", str(scan_dir), "--min-mb", "0", "--verify-native", "--json"]
    )
    assert cli_res.exit_code == 0, cli_res.output
    cli_payload = json.loads(cli_res.stdout)
    assert cli_payload["ok"] is True
    assert cli_payload["rollback_verified"] is True

    # Missing large-files capability (like 0.1.0) degrades cleanly with rollback_verified=True
    fake_v1 = _write_fake_native_binary(tmp_path / "fixos-native-v1", include_large_files=False)
    res_v1 = run_native_scanner_canary([scan_dir], executable=fake_v1, min_bytes=1024, limit=10)
    assert res_v1["ok"] is False
    assert res_v1["fallback_reason"] == "capabilities_missing_large_files"
    assert res_v1["rollback_verified"] is True

    assert "storage.native_canary" in _read_emitted_actions(urtlog_dir)


def test_watch_daemon_emits_urtlog_and_cooldown_remediates(tmp_path: Path, monkeypatch):
    urtlog_dir = tmp_path / "urtlog"
    monkeypatch.setenv("FIXOS_URTLOG_STATE_DIR", str(urtlog_dir))

    fake_snapshot = {
        "resources": {
            "disk": {"percent": 99.0},
            "memory": {"percent": 40.0},
            "cpu": {"percent": 10.0},
        },
        "alerts": [
            {
                "resource": "disk",
                "severity": "critical",
                "message": "Wolne miejsce krytycznie niskie (1 GiB)",
            }
        ],
    }

    monkeypatch.setattr(
        "fixos.diagnostics.quick_snapshot.collect_quick_snapshot",
        lambda hours=6: fake_snapshot,
    )
    monkeypatch.setattr("fixos.watch.PluginRegistry.discover", lambda self: None)
    monkeypatch.setattr("fixos.watch.PluginRegistry.run", lambda self, modules=None: [])
    monkeypatch.setattr("fixos.watch.WatchDaemon._notify", staticmethod(lambda _msg: None))

    remediate_calls: list[dict] = []

    def fake_remediate(quick: dict) -> dict:
        remediate_calls.append(quick)
        return {"ok": True, "status": "ok", "freed_bytes": 123456}

    daemon = WatchDaemon(
        interval=0,
        alert_on=Severity.WARNING,
        max_iterations=2,
        auto_remediate=True,
        remediate_cooldown=1800,
        emit_urtlog=True,
        remediate_fn=fake_remediate,
    )
    daemon.run()

    # Cooldown bounds remediation to 1 execution across both critical iterations
    assert len(remediate_calls) == 1
    assert len(daemon.remediation_history) == 1

    recorded_actions = _read_emitted_actions(urtlog_dir)
    assert "watch.alert" in recorded_actions
    assert "watch.remediate" in recorded_actions


def test_collect_unresolved_triage_and_auto_state_retention_escalation(tmp_path: Path, monkeypatch):
    state_root = tmp_path / ".local" / "state"
    old_day = state_root / "telemetry" / "2020" / "01" / "02"
    old_day.mkdir(parents=True)
    old_file = old_day / "events.jsonl"
    old_file.write_bytes(b"a" * 4096)
    old_ts = datetime(2020, 1, 2, 12, 0).timestamp()
    os.utime(old_file, (old_ts, old_ts))
    os.utime(old_day, (old_ts, old_ts))

    today_str = datetime.now().astimezone().date().strftime("%Y/%m/%d")
    fresh_day = state_root / "telemetry" / today_str
    fresh_day.mkdir(parents=True)
    fresh_file = fresh_day / "events.jsonl"
    fresh_file.write_bytes(b"b" * 1024)

    monkeypatch.setattr(
        "fixos.cli._auto_cleanup.collect_unresolved_pressure_triage",
        collect_unresolved_pressure_triage,
    )
    triage = collect_unresolved_pressure_triage(
        tmp_path, max_seconds=2.0, max_entries=500, limit=5
    )
    assert triage["reclaimable_state_partition_bytes"] >= 4096
    assert triage["reclaimable_state_stores"][0]["old_days"] == 1

    monkeypatch.setattr(
        "fixos.diagnostics.state_retention.DEFAULT_STATE_ROOTS", (str(state_root),)
    )
    monkeypatch.setattr(
        shutil,
        "disk_usage",
        lambda _p: SimpleNamespace(total=100 * 1024**3, used=99 * 1024**3, free=1024**3),
    )
    monkeypatch.setattr(
        "fixos.diagnostics.quick_snapshot.collect_quick_snapshot",
        lambda: {"alerts": [], "resources": {}},
    )
    monkeypatch.setattr(
        "fixos.diagnostics.memory_candidates.capture_memory_snapshot",
        lambda: {"ram_available_bytes": 1024**3, "swap_used_bytes": 0, "swap_total_bytes": 0},
    )
    monkeypatch.setattr(
        "fixos.diagnostics.memory_candidates.has_critical_memory_pressure",
        lambda _snap: False,
    )

    res = CliRunner().invoke(
        cli,
        [
            "auto",
            "--yes",
            "--no-llm",
            "--max-fixes",
            "0",
            "--free-gb",
            "10",
            "--no-tmp",
            "--no-user-cache",
            "--no-jetbrains",
            "--no-build-cache",
            "--no-docker-build-cache",
            "--no-journal",
            "--no-trash",
            "--no-thumbnails",
            "--state-retention-on-pressure",
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    payload = json.loads(res.stdout)
    assert "state-retention-pressure" in payload["steps_executed"]
    assert not old_day.exists()
    assert fresh_file.exists()
