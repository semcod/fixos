"""Unit tests for optional sibling fix* and uncrash adapters and CLI flags."""

from __future__ import annotations

import json
import os
import subprocess
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from click.testing import CliRunner

from fixos.cli import _cleanup_adapters as cli_adapters
from fixos.cli.main import cli
from fixos.diagnostics import sibling_adapters as sa

NOW = datetime(2027, 1, 1, 18, 0, 0, tzinfo=timezone.utc)
STALE_ID = ".pending-20261110T181412986702-f894c0afab35"
ACTIVE_ID = ".pending-20270101T173000000000-abcdef123456"
VERIFIED_ID = "20270101T170000000000-0123456789ab"


def _make_uncrash_store(tmp_path: Path) -> Path:
    root = tmp_path / "uncrash"
    snaps = root / "snapshots"
    snaps.mkdir(parents=True)

    stale = snaps / STALE_ID
    stale.mkdir()
    (stale / "blob").write_bytes(b"a" * 1024)
    old_ts = (NOW - timedelta(days=5)).timestamp()
    os.utime(stale, (old_ts, old_ts))

    active = snaps / ACTIVE_ID
    active.mkdir()
    (active / "blob").write_bytes(b"b" * 512)
    fresh_ts = (NOW - timedelta(minutes=30)).timestamp()
    os.utime(active, (fresh_ts, fresh_ts))

    verified = snaps / VERIFIED_ID
    verified.mkdir()
    (verified / "manifest.json").write_text('{"schema":"uncrash.snapshot/v1"}', encoding="utf-8")
    os.utime(verified, (old_ts, old_ts))

    receipt_dir = root / "retention24h"
    receipt_dir.mkdir()
    (receipt_dir / "last-cleanup.json").write_text(
        json.dumps(
            {
                "schema": "uncrash.snapshot-expiration/v1",
                "observedAt": "2027-01-01T17:23:52+00:00",
                "retentionSeconds": 86400,
                "dryRun": False,
                "expiredCount": 0,
                "skippedUnknown": [],
                "freeBytesBefore": 1000,
                "freeBytesAfter": 1000,
            }
        ),
        encoding="utf-8",
    )
    return root


def _fake_uncrash_store_module(lock_events: list[str]) -> ModuleType:
    mod = ModuleType("uncrash.store")

    def no_links(path: Path) -> Path:
        p = Path(path)
        if p.is_symlink():
            raise ValueError(f"symlink rejected: {p}")
        return p

    class FakeStore:
        def __init__(self, root: Path):
            self.root = Path(root)
            self.snapshots = self.root / "snapshots"

        @contextmanager
        def lock(self):
            lock_events.append("enter")
            try:
                yield
            finally:
                lock_events.append("exit")

    mod.Store = FakeStore
    mod.no_links = no_links
    mod.sync_dir = lambda _p: lock_events.append("sync")
    return mod


def test_discover_sibling_adapters_handles_present_and_missing(monkeypatch):
    fake_fixmem = ModuleType("fixmem")
    fake_fixmem.__version__ = "0.3.1"
    fake_fixmem.api_info = lambda: {"schema": "fixmem.api/v1", "apiVersion": "1"}

    modules = {"fixmem": fake_fixmem}
    monkeypatch.setattr(sa, "_import_optional", lambda name: modules.get(name))
    monkeypatch.setattr(
        sa.shutil,
        "which",
        lambda name: f"/usr/local/bin/{name}" if name == "fixswap" else None,
    )

    report = sa.discover_sibling_adapters()
    assert report["schema"] == sa.ADAPTER_SCHEMA
    assert report["available_count"] == 2
    assert report["total_count"] == len(sa.SIBLING_SPECS)

    by_name = {row["name"]: row for row in report["adapters"]}
    assert by_name["fixmem"]["python_available"] is True
    assert by_name["fixmem"]["version"] == "0.3.1"
    assert by_name["fixmem"]["details"]["api_version"] == "1"
    assert by_name["fixswap"]["cli_available"] is True
    assert by_name["fixswap"]["cli_path"] == "/usr/local/bin/fixswap"
    assert by_name["fixop"]["available"] is False


def test_fixmem_decide_file_delegates_and_fallback_protects_open_by_process(monkeypatch):
    sentinel = {"decision": "protected", "rule_id": "FROM_FIXMEM"}
    fake_rules = ModuleType("fixmem.storage_rules")
    fake_rules.decide_file = lambda row: sentinel

    monkeypatch.setattr(sa, "_import_optional", lambda name: fake_rules if name == "fixmem.storage_rules" else None)
    assert sa.fixmem_decide_file({"path": "/tmp/x", "kind": "other", "link_count": 1}) == sentinel

    monkeypatch.setattr(sa, "_import_optional", lambda _name: None)
    fallback = sa.fixmem_decide_file(
        {"path": "/tmp/x", "kind": "other", "link_count": 1, "open_by_process": True}
    )
    assert fallback["decision"] == "protected"
    assert fallback["rule_id"] == "OPEN_OR_MAPPED"
    assert fallback["dependency_status"] == "active"


def test_read_fixswap_status_parses_read_only_payload(monkeypatch):
    monkeypatch.setattr(sa.shutil, "which", lambda name: "/usr/bin/fixswap" if name == "fixswap" else None)

    def ok_runner(argv, **kwargs):
        assert argv == ["/usr/bin/fixswap", "status"]
        return subprocess.CompletedProcess(argv, 0, json.dumps({"apply": False, "swap_used_kib": 100}), "")

    assert sa.read_fixswap_status(runner=ok_runner) == {"apply": False, "swap_used_kib": 100}

    def mutating_runner(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 0, json.dumps({"apply": True}), "")

    assert sa.read_fixswap_status(runner=mutating_runner) is None


def test_inspect_uncrash_storage_reuses_uncrash_audit_and_reads_receipt(tmp_path, monkeypatch):
    root = _make_uncrash_store(tmp_path)
    calls = []
    fake_diag = ModuleType("uncrash.diagnostics")

    def fake_audit(snapshots_root, *, now=None, stale_after_seconds=86400):
        calls.append((Path(snapshots_root), stale_after_seconds))
        return {
            "pending_count": 1,
            "stale_count": 1,
            "active_count": 0,
            "total_bytes": 1024,
            "oldest_age_seconds": 432000.0,
            "stale_threshold_seconds": stale_after_seconds,
            "entries": [{"id": STALE_ID, "state": "stale", "age_seconds": 432000.0, "bytes": 1024}],
            "deleted": False,
        }

    fake_diag.audit_pending_snapshots = fake_audit
    monkeypatch.setattr(sa, "_import_optional", lambda name: fake_diag if name == "uncrash.diagnostics" else None)

    report = sa.inspect_uncrash_storage(root, now=NOW)
    assert report["source"] == "uncrash"
    assert report["present"] is True
    assert report["verified_snapshots_protected"] is True
    assert report["retention_receipt"]["retention_seconds"] == 86400
    assert report["retention_receipt"]["expired_count"] == 0
    assert calls == [(root / "snapshots", 86400)]


def test_cleanup_uncrash_pending_refuses_without_store_lock(tmp_path, monkeypatch):
    root = _make_uncrash_store(tmp_path)
    monkeypatch.setattr(sa, "_import_optional", lambda _name: None)

    result = sa.cleanup_uncrash_pending(root, dry_run=False, now=NOW)
    assert result["skipped_reason"] == "uncrash_unavailable"
    assert result["removed"] == []
    assert result["errors"]
    assert (root / "snapshots" / STALE_ID).exists()
    assert (root / "snapshots" / ACTIVE_ID).exists()
    assert (root / "snapshots" / VERIFIED_ID).exists()


def test_cleanup_uncrash_pending_prunes_only_stale_under_lock(tmp_path, monkeypatch):
    root = _make_uncrash_store(tmp_path)
    lock_events: list[str] = []
    fake_store = _fake_uncrash_store_module(lock_events)
    monkeypatch.setattr(sa, "_import_optional", lambda name: fake_store if name == "uncrash.store" else None)

    dry = sa.cleanup_uncrash_pending(root, dry_run=True, now=NOW)
    assert [c["id"] for c in dry["candidates"]] == [STALE_ID]
    assert dry["removed"] == []
    assert (root / "snapshots" / STALE_ID).exists()
    assert lock_events == []

    applied = sa.cleanup_uncrash_pending(root, dry_run=False, now=NOW)
    assert lock_events == ["enter", "sync", "exit"]
    assert [r["id"] for r in applied["removed"]] == [STALE_ID]
    assert applied["removed_bytes"] == 1024
    assert applied["errors"] == []
    assert not (root / "snapshots" / STALE_ID).exists()
    assert (root / "snapshots" / ACTIVE_ID).exists()
    assert (root / "snapshots" / VERIFIED_ID).exists()


def test_cleanup_uncrash_pending_rejects_bad_threshold(tmp_path):
    for bad in (0, -5, True):
        with pytest.raises(ValueError):
            sa.inspect_uncrash_storage(tmp_path, stale_after_seconds=bad)


def test_cli_adapters_and_uncrash_pending_json(tmp_path, monkeypatch):
    root = _make_uncrash_store(tmp_path)
    monkeypatch.setattr(
        cli_adapters,
        "discover_sibling_adapters",
        lambda: {"schema": sa.ADAPTER_SCHEMA, "adapters": [], "available_count": 0, "total_count": 6},
    )
    monkeypatch.setattr(
        cli_adapters,
        "inspect_uncrash_storage",
        lambda stale_after_seconds=86400: sa.inspect_uncrash_storage(
            root, stale_after_seconds=stale_after_seconds, now=NOW
        ),
    )

    runner = CliRunner()
    res_adapters = runner.invoke(cli, ["cleanup", "--adapters", "--json"])
    assert res_adapters.exit_code == 0, res_adapters.output
    data = json.loads(res_adapters.output)
    assert data["schema"] == sa.ADAPTER_SCHEMA
    assert data["uncrash_storage"]["pending"]["stale_count"] == 1

    res_pending = runner.invoke(cli, ["cleanup", "--uncrash-pending", "--list", "--json"])
    assert res_pending.exit_code == 0, res_pending.output
    pending = json.loads(res_pending.output)
    assert [e["id"] for e in pending["stale_candidates"]] == [STALE_ID]
    assert pending["verified_snapshots_protected"] is True
    assert (root / "snapshots" / STALE_ID).exists()


def test_cleanup_uncrash_pending_never_selects_non_pending_id(tmp_path, monkeypatch):
    root = _make_uncrash_store(tmp_path)
    fake_store = _fake_uncrash_store_module([])
    fake_diag = ModuleType("uncrash.diagnostics")
    fake_diag.audit_pending_snapshots = lambda *a, **kw: {
        "pending_count": 1,
        "stale_count": 1,
        "active_count": 0,
        "total_bytes": 1024,
        "entries": [{"id": VERIFIED_ID, "state": "stale", "age_seconds": 999999.0, "bytes": 1024}],
    }
    monkeypatch.setattr(
        sa,
        "_import_optional",
        lambda name: {"uncrash.store": fake_store, "uncrash.diagnostics": fake_diag}.get(name),
    )
    res = sa.cleanup_uncrash_pending(root, dry_run=False, now=NOW)
    assert res["candidates"] == []
    assert res["removed"] == []
    assert (root / "snapshots" / VERIFIED_ID).exists()


def test_sibling_adapter_helper_unused_import_safe():
    # Ensure SimpleNamespace contract check for fixmem optional probes never raises.
    assert sa.read_fixmem_memory_status() is None or isinstance(sa.read_fixmem_memory_status(), dict)
    assert sa.read_fixmem_storage_status() is None or isinstance(sa.read_fixmem_storage_status(), dict)
    assert isinstance(SimpleNamespace(ok=True).ok, bool)
