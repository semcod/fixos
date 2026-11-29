"""Unit tests for canonical and fail-open uritime.urtlog.record/v2 emission in fixOS."""

from __future__ import annotations

import importlib
import json

from fixos.diagnostics import project_scanner as ps
from fixos.diagnostics import urtlog_emit
from fixos.diagnostics.urtlog_emit import (
    FIXOS_ACTOR,
    URTLOG_RECORD_SCHEMA,
    emit_cleanup_summary,
    emit_cleanup_veto,
    emit_urtlog_record,
)


def _load_urtlog():
    try:
        return importlib.import_module("urtlog")
    except ImportError:
        return None


def test_emit_urtlog_record_noop_when_unconfigured(monkeypatch):
    monkeypatch.delenv("FIXOS_URTLOG_STATE_DIR", raising=False)
    monkeypatch.delenv("URTLOG_STATE_DIR", raising=False)
    assert emit_urtlog_record(action="fixos.test", uri="proc://semcod/fixos/test/v1") is False


def test_emit_cleanup_veto_fail_open_on_unwritable_path(tmp_path):
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("file", encoding="utf-8")
    ok = emit_cleanup_veto(
        target="/tmp/demo",
        verdict="HOLD_PROTECTED",
        veto_codes=("VETO_ACTIVE_LEASE",),
        reasons=("Active lease",),
        state_dir=blocker,
    )
    assert ok is False


def test_fallback_spool_writes_canonical_v2_without_corrupting_events_jsonl(tmp_path, monkeypatch):
    monkeypatch.setenv("URTLOG_STATE_DIR", str(tmp_path))
    monkeypatch.delenv("URTLOG_API_URL", raising=False)
    monkeypatch.delenv("FIXOS_URTLOG_API_URL", raising=False)
    monkeypatch.setattr(urtlog_emit.importlib, "import_module", lambda name: (_ for _ in ()).throw(ImportError("no urtlog")))

    ok = emit_cleanup_summary(
        mode="auto",
        reclaimed_bytes=1024 * 1024,
        steps=["user-cache", "docker-build-cache"],
        dry_run=False,
    )
    assert ok is True
    # UrtLogStore journal must remain untouched in zero-dependency fallback mode.
    assert not (tmp_path / "events.jsonl").exists()
    spool_file = tmp_path / "fixos-events.jsonl"
    assert spool_file.is_file()
    records = [json.loads(line) for line in spool_file.read_text(encoding="utf-8").splitlines()]
    assert len(records) == 1
    rec = records[0]
    assert rec["schema"] == URTLOG_RECORD_SCHEMA
    assert rec["actor"] == FIXOS_ACTOR
    assert rec["status"] == "succeeded"
    assert rec["uri"]["raw"] == "proc://semcod/fixos/cleanup/v1"
    assert rec["metadata"]["action"] == "fixos.cleanup_summary"
    assert rec["metadata"]["details"]["reclaimed_bytes"] == 1024 * 1024
    assert rec["metadata"]["details"]["steps"] == ["user-cache", "docker-build-cache"]


def test_project_scanner_emits_canonical_urtlog_when_installed_else_spools(tmp_path, monkeypatch):
    urtlog_dir = tmp_path / "urtlog"
    monkeypatch.setenv("FIXOS_URTLOG_STATE_DIR", str(urtlog_dir))

    proj = tmp_path / "leased_repo"
    (proj / ".git").mkdir(parents=True)
    lease_dir = proj / ".subactor" / "leases"
    lease_dir.mkdir(parents=True)
    (lease_dir / "ticket-001--demo.json").write_text(
        json.dumps({"ticketId": "ticket-001", "phase": "claimed", "ownerActor": "agent:codex"}),
        encoding="utf-8",
    )

    report = ps.evaluate_cleanup_vetos(proj)
    assert report.verdict == ps.VERDICT_HOLD_PROTECTED

    urtlog_mod = _load_urtlog()
    if urtlog_mod is not None:
        with urtlog_mod.UrtLogStore(urtlog_dir) as store:
            ctx = urtlog_mod.AccessContext(
                FIXOS_ACTOR,
                roles=frozenset({"assistant"}),
                groups=frozenset({"ops"}),
                max_sensitivity="internal",
            )
            rows = store.query(ctx, source="fixos")
            chain = store.verify_chain()
        assert chain["ok"] is True
        assert len(rows) == 1
        rec = rows[0]
        assert rec["schema"] == URTLOG_RECORD_SCHEMA
        assert rec["status"] == "canceled"
        assert rec["metadata"]["original_status"] == "blocked"
        assert rec["metadata"]["action"] == "fixos.cleanup_veto"
        assert ps.VETO_ACTIVE_LEASE in rec["metadata"]["details"]["veto_codes"]
    else:
        spool_file = urtlog_dir / "fixos-events.jsonl"
        assert spool_file.is_file()
        records = [json.loads(line) for line in spool_file.read_text(encoding="utf-8").splitlines()]
        assert len(records) == 1
        assert records[0]["status"] == "canceled"
        assert records[0]["metadata"]["original_status"] == "blocked"
        assert ps.VETO_ACTIVE_LEASE in records[0]["metadata"]["details"]["veto_codes"]
