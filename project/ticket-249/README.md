# Ticket 249: fix(hitl): enforce dry-run across HITL session and command handlers

- **ID**: ticket-249
- **Owner**: `agent:antigravity`
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-21
- **Issue**: Part of `#302` (`fix(hitl): enforce --dry-run at every command execution path`)

## Goal and scope

Propagate `dry_run: bool = False` end-to-end inside the HITL agent core so that running in dry-run mode never executes subprocesses or interactive execution prompts while keeping dangerous-command/package-cleanup safety guards active:

- `fixos/agent/hitl.py`: `run_hitl_session(..., dry_run: bool = False)` forwards `dry_run` to `HITLSession`.
- `fixos/agent/hitl_session.py`: `HITLSession(..., dry_run: bool = False)` and wrapper pass `dry_run` to `handlers.parse_user_input(...)`.
- `fixos/agent/session_handlers.py`: `run_single_command`, `_remediation_feedback`, `_execute_remediation_action`, `handle_execute_all`, `handle_fix_by_number`, `handle_direct_command`, and `parse_user_input` enforce preview-only `DRY_RUN` behavior when `dry_run=True` without marking findings completed.
- `tests/unit/test_hitl_dry_run.py`: deterministic unit tests covering all HITL dry-run and normal execution paths.

### Deferred CLI follow-up

Wiring `dry_run=dry_run` at the single CLI call site in `fixos/cli/fix_cmd.py` is intentionally excluded from `ticket-249` because `fixos/cli/fix_cmd.py` is held by already-merged foreign worktree `ticket-233--auto-pressure-reporting` (`GOV-WORK-START-001`) and will be delivered in a 1-line follow-up ticket after `ticket-233` is retired.

## Acceptance criteria

- [x] AC-01: `run_hitl_session` and `HITLSession._process_turn` forward `dry_run=True` into `parse_user_input` with default `False`.
- [x] AC-02: `run_single_command`, `[N]`, `[A]`, and `!cmd` paths never call `run_command` or `ask_execute_prompt` in dry-run mode, emit `mode="DRY_RUN"` receipts, keep fixes uncompleted, and still block dangerous commands.
- [x] AC-03: Existing HITL tests pass without regression when `dry_run=False`.
- [x] AC-04: `./project/governance-check.sh` and `wellman check` pass.

## Verification

```bash
.venv/bin/python -m pytest -q tests/unit/test_hitl_dry_run.py tests/unit/test_core.py tests/unit/test_llm_auth_stop.py tests/e2e/test_anonymization_layers.py tests/e2e/test_hitl_multiturn_and_snapshot_recovery.py
./project/governance-check.sh
wellman check
```
