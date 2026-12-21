"""Tests for opt-in AI agent session retention cleanup (--ai-sessions)."""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

from click.testing import CliRunner

from fixos.cli import cleanup_cmd
from fixos.cli._cleanup_space import CLEANUP_POLICIES
from fixos.core.service_cleanup_usecase import CleanupCliRequest, resolve_cleanup_route
from fixos.diagnostics.ai_sessions import clean_ai_sessions, scan_ai_sessions


def _make_file(path: Path, size_bytes: int, age_days: int, now_ts: float, *, touch_parent: bool = False) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"a" * size_bytes)
    ts = now_ts - age_days * 86400.0
    os.utime(path, (ts, ts))
    if touch_parent:
        os.utime(path.parent, (ts, ts))
    return path


def test_scan_and_clean_codex_antigravity_claude_with_open_and_metadata_guards(tmp_path):
    home = tmp_path / "home"
    now_ts = 1_800_000_000.0
    today = date(2026, 12, 21)

    # Codex: one expired partition (2026/10/01), one open expired partition (2026/10/02),
    # one recent partition (2026/12/15), and sibling sqlite metadata
    codex_old = _make_file(
        home / ".codex" / "sessions" / "2026" / "10" / "01" / "rollout-a.jsonl",
        4096,
        80,
        now_ts,
        touch_parent=True,
    )
    codex_open = _make_file(
        home / ".codex" / "sessions" / "2026" / "10" / "02" / "rollout-b.jsonl",
        4096,
        79,
        now_ts,
        touch_parent=True,
    )
    codex_recent = _make_file(
        home / ".codex" / "sessions" / "2026" / "12" / "15" / "rollout-c.jsonl", 2048, 6, now_ts
    )
    codex_state = _make_file(home / ".codex" / "state_5.sqlite", 1024, 90, now_ts)

    # Antigravity CLI: expired .db, open expired .db, recent .db, and metadata DB
    ag_old = _make_file(
        home / ".gemini" / "antigravity-cli" / "conversations" / "old.db", 8192, 45, now_ts
    )
    ag_open = _make_file(
        home / ".gemini" / "antigravity-cli" / "conversations" / "active.db", 8192, 45, now_ts
    )
    ag_recent = _make_file(
        home / ".gemini" / "antigravity-cli" / "conversations" / "recent.pb", 2048, 5, now_ts
    )
    ag_meta = _make_file(
        home / ".gemini" / "antigravity-cli" / "conversation_summaries.db", 1024, 90, now_ts
    )

    # Claude Code transcripts
    claude_old = _make_file(
        home / ".claude" / "projects" / "repo-a" / "old.jsonl", 3072, 40, now_ts
    )
    claude_recent = _make_file(
        home / ".claude" / "projects" / "repo-a" / "recent.jsonl", 1024, 2, now_ts
    )

    open_paths = {codex_open.resolve(), ag_open.resolve()}
    reports = scan_ai_sessions(
        days=30,
        home=home,
        today=today,
        now=now_ts,
        open_paths=open_paths,
    )
    by_src = {r.source: r for r in reports}
    assert set(by_src) == {"codex", "antigravity", "claude"}

    assert [c.path for c in by_src["codex"].candidates] == [codex_old.parent]
    assert by_src["codex"].kept_count == 1
    assert by_src["codex"].skipped_open_count == 1

    assert [c.path for c in by_src["antigravity"].candidates] == [ag_old]
    assert by_src["antigravity"].kept_count == 1
    assert by_src["antigravity"].skipped_open_count == 1

    assert [c.path for c in by_src["claude"].candidates] == [claude_old]
    assert by_src["claude"].kept_count == 1

    dry_res = clean_ai_sessions(reports, days=30, dry_run=True, open_paths=open_paths)
    assert dry_res.bytes_freed == 4096 + 8192 + 3072
    assert codex_old.exists() and ag_old.exists() and claude_old.exists()

    res = clean_ai_sessions(reports, days=30, dry_run=False, open_paths=open_paths)
    assert res.removed_count == 3
    assert res.bytes_freed == 4096 + 8192 + 3072
    assert res.errors == []
    assert not codex_old.exists()
    assert not (home / ".codex" / "sessions" / "2026" / "10" / "01").exists()
    assert codex_open.exists()
    assert codex_recent.exists()
    assert codex_state.exists()
    assert not ag_old.exists()
    assert ag_open.exists()
    assert ag_recent.exists()
    assert ag_meta.exists()
    assert not claude_old.exists()
    assert claude_recent.exists()


def test_source_filter_and_routing_and_policy():
    decision_flag = resolve_cleanup_route(CleanupCliRequest(ai_sessions=True, days=30))
    assert decision_flag.kind == "space_action"
    assert decision_flag.action_name == "ai-sessions"
    assert decision_flag.effective_days == 30.0

    decision_opt = resolve_cleanup_route(CleanupCliRequest(cleanup="ai-sessions", retention="14d"))
    assert decision_opt.kind == "space_action"
    assert decision_opt.action_name == "ai-sessions"
    assert decision_opt.effective_days == 14.0

    pol = next(p for p in CLEANUP_POLICIES if p["id"] == "ai-sessions")
    assert pol["flag"] == "--ai-sessions"
    assert pol["direct"] is True
    assert pol["risk_level"] == "review"
    assert pol["default_safe"] is False


def test_cli_ai_sessions_dry_run_and_yes_json(tmp_path, monkeypatch):
    home = tmp_path / "home"
    now_ts = 1_800_000_000.0
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr("fixos.diagnostics.ai_sessions.time.time", lambda: now_ts)
    monkeypatch.setattr("fixos.diagnostics.ai_sessions._today", lambda: date(2026, 12, 21))
    monkeypatch.setattr("fixos.diagnostics.ai_sessions.collect_open_paths", lambda _roots: set())

    old_ag = _make_file(
        home / ".gemini" / "antigravity-cli" / "conversations" / "stale.db", 4096, 45, now_ts
    )
    old_claude = _make_file(
        home / ".claude" / "projects" / "p1" / "stale.jsonl", 2048, 45, now_ts
    )

    runner = CliRunner()
    dry = runner.invoke(
        cleanup_cmd.cleanup_services,
        ["--ai-sessions", "--days", "30", "--match", "antigravity", "--dry-run", "--json"],
    )
    assert dry.exit_code == 0
    dry_payload = json.loads(dry.output)
    assert dry_payload["dry_run"] is True
    assert dry_payload["total_candidates"] == 1
    assert dry_payload["total_reclaimable_bytes"] == 4096
    assert old_ag.exists() and old_claude.exists()

    applied = runner.invoke(
        cleanup_cmd.cleanup_services,
        ["--ai-sessions", "--days", "30", "--yes", "--json"],
    )
    assert applied.exit_code == 0
    app_payload = json.loads(applied.output)
    assert app_payload["dry_run"] is False
    assert app_payload["removed_count"] == 2
    assert app_payload["bytes_freed"] == 6144
    assert not old_ag.exists()
    assert not old_claude.exists()
