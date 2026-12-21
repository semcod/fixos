"""Tests for read-only AI IDE state and stale state store reporting."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

from fixos.diagnostics.ai_ide_state import classify_ai_ide_root, scan_ai_ide_state
from fixos.diagnostics.service_scanner import ServiceDataScanner, ServiceType
from fixos.diagnostics.state_retention import scan_stale_state_stores


def _write(path: Path, megabytes: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        handle.write(b"x" * (megabytes * 1024 * 1024))


def test_scan_ai_ide_state_classifies_cache_and_user_data(tmp_path):
    home = tmp_path / "home"
    config = home / ".config"
    data = home / ".local" / "share"
    _write(home / ".codex" / "cache" / "blob", 3)
    _write(home / ".codex" / "sessions" / "session.jsonl", 5)
    _write(home / ".qoder" / "cache" / "blob", 2)
    _write(home / ".qoder" / "shared_client" / "state.bin", 4)
    _write(config / "Cursor" / "Cache" / "blob", 1)
    _write(config / "Cursor" / "User" / "globalStorage" / "state.db", 6)

    reports = {
        report.label: report
        for report in scan_ai_ide_state(home=home, config_home=config, data_home=data)
    }

    codex = reports["Codex"]
    assert codex.cache_bytes == pytest.approx(3 * 1024 * 1024, rel=0.02)
    assert codex.user_data_bytes == pytest.approx(5 * 1024 * 1024, rel=0.02)
    assert codex.risk_level == "review"
    assert (home / ".codex" / "cache") in codex.cache_paths
    assert (home / ".codex" / "sessions") in codex.user_data_paths

    qoder = reports["Qoder"]
    assert qoder.cache_bytes == pytest.approx(2 * 1024 * 1024, rel=0.02)
    assert qoder.user_data_bytes == pytest.approx(4 * 1024 * 1024, rel=0.02)

    cursor = reports["Cursor"]
    assert cursor.cache_bytes == pytest.approx(1 * 1024 * 1024, rel=0.02)
    assert cursor.user_data_bytes == pytest.approx(6 * 1024 * 1024, rel=0.02)


def test_cache_only_root_is_safe(tmp_path):
    root = tmp_path / "codex"
    _write(root / "cache" / "blob", 2)
    report = classify_ai_ide_root(root, label="Codex", family="codex")
    assert report is not None
    assert report.risk_level == "safe"
    assert report.user_data_bytes <= 4096


def test_service_scanner_reports_ai_ide_root_review_only(tmp_path, monkeypatch):
    root = tmp_path / "codex"
    _write(root / "cache" / "blob", 2)
    _write(root / "sessions" / "session.jsonl", 5)
    monkeypatch.setitem(
        ServiceDataScanner.SERVICE_PATHS, ServiceType.AI_IDE_STATE, [str(root)]
    )
    entries = ServiceDataScanner(threshold_mb=0).scan_service(ServiceType.AI_IDE_STATE)
    assert len(entries) == 1
    entry = entries[0]
    assert entry.risk_level == "review"
    assert entry.can_cleanup is False
    assert entry.cleanup_command == ""
    assert entry.details["safe_cache_mb"] == pytest.approx(2.0, rel=0.02)
    assert entry.details["user_data_mb"] == pytest.approx(5.0, rel=0.02)


def test_docker_timeout_defaults_to_twenty_seconds(monkeypatch):
    captured = {}

    def fake_run(*args, **kwargs):
        captured["timeout"] = kwargs.get("timeout")
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=captured["timeout"])

    monkeypatch.delenv("FIXOS_DOCKER_TIMEOUT", raising=False)
    monkeypatch.setattr("fixos.diagnostics.service_scanner.subprocess.run", fake_run)
    scanner = ServiceDataScanner(threshold_mb=0)
    assert scanner._get_docker_daemon_usage(refresh=True) is None
    assert captured["timeout"] == 20
    assert any("20 s" in warning for warning in scanner.scan_warnings)


def test_scan_stale_state_stores_requires_old_and_large(tmp_path):
    old_store = tmp_path / "old-store"
    new_store = tmp_path / "new-store"
    _write(old_store / "staging" / "blob", 2)
    _write(new_store / "staging" / "blob", 2)
    old = time.time() - 30 * 86400
    os.utime(old_store / "staging" / "blob", (old, old))
    os.utime(old_store / "staging", (old, old))
    os.utime(old_store, (old, old))

    stores = scan_stale_state_stores(days=14, roots=[tmp_path], min_bytes=1024 * 1024)
    assert [store.path.name for store in stores] == ["old-store"]
    assert stores[0].bytes >= 2 * 1024 * 1024


def test_scan_ai_ide_state_classifies_antigravity_and_claude(tmp_path):
    home = tmp_path / "home"
    config = home / ".config"
    data = home / ".local" / "share"
    _write(home / ".gemini" / "antigravity-cli" / "cache" / "idx.bin", 2)
    _write(home / ".gemini" / "antigravity-cli" / "conversations" / "old.db", 5)
    _write(home / ".claude" / "debug" / "trace.log", 1)
    _write(home / ".claude" / "projects" / "proj-a" / "session.jsonl", 4)

    reports = {
        report.label: report
        for report in scan_ai_ide_state(home=home, config_home=config, data_home=data)
    }

    ag = reports["Antigravity CLI"]
    assert ag.cache_bytes == pytest.approx(2 * 1024 * 1024, rel=0.02)
    assert ag.user_data_bytes == pytest.approx(5 * 1024 * 1024, rel=0.02)
    assert (home / ".gemini" / "antigravity-cli" / "cache") in ag.cache_paths
    assert (home / ".gemini" / "antigravity-cli" / "conversations") in ag.user_data_paths

    claude = reports["Claude"]
    assert claude.cache_bytes == pytest.approx(1 * 1024 * 1024, rel=0.02)
    assert claude.user_data_bytes == pytest.approx(4 * 1024 * 1024, rel=0.02)
    assert (home / ".claude" / "debug") in claude.cache_paths
    assert (home / ".claude" / "projects") in claude.user_data_paths
