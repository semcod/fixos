# Ticket 253: Add opt-in AI agent session retention cleanup (--ai-sessions)

- **ID**: ticket-253
- **Owner**: `agent:antigravity`
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-21

## Goal and scope

Add opt-in age-bounded AI agent session and conversation transcript retention cleanup (`fixos cleanup --ai-sessions`) across Codex CLI (`~/.codex/sessions/YYYY/MM/DD`), Antigravity CLI (`~/.gemini/antigravity-cli/conversations/*.db|*.pb`), and Claude Code (`~/.claude/projects/*/*.jsonl`), with `/proc/*/fd` open-file guards, metadata DB preservation, `--match` source filtering, `--days`/`--retention`/`--dry-run`/`--list`/`--yes`/`--json`, and Antigravity/Claude state classification in `fixos/diagnostics/ai_ide_state.py`.

## Acceptance criteria

- [x] AC-01: `fixos cleanup --ai-sessions` scans and cleans Codex, Antigravity CLI, and Claude session stores older than `--days` (default 30) while guarding open `/proc` handles, symlinks, and sibling metadata databases, with targeted unit tests and `ruff check` passing cleanly.
- [x] AC-02: `./project/governance-check.sh` and `wellman check` pass cleanly in the ticket worktree.

## Verification

```bash
.venv/bin/python -m pytest -q tests/unit/test_ai_sessions.py tests/unit/test_ai_ide_state.py tests/unit/test_service_cleanup_usecase.py tests/unit/test_cleanup_retention.py tests/unit/test_cleanup_cmd.py tests/unit/test_state_retention.py
.venv/bin/ruff check fixos/diagnostics/ai_ide_state.py fixos/diagnostics/ai_sessions.py fixos/cli/_cleanup_ai_sessions.py fixos/cli/_cleanup_space.py fixos/cli/cleanup_cmd.py fixos/core/service_cleanup_usecase.py tests/unit/test_ai_ide_state.py tests/unit/test_ai_sessions.py
./project/governance-check.sh
wellman check
```
