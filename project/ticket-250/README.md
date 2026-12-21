# Ticket 250: fix(cli): forward --dry-run to HITL session in fix command

- **ID**: ticket-250
- **Owner**: `agent:antigravity`
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-21
- **Issue**: Closes `#302` (`fix(hitl): enforce --dry-run at every command execution path`)

## Goal and scope

Pass `dry_run=dry_run` from `_run_agent_session` in `fixos/cli/fix_cmd.py` into `run_hitl_session(...)` so CLI invocations (`fixos fix --mode hitl --dry-run`) never execute remediation or verification commands, completing `#302` on top of PR `#329`.

## Acceptance criteria

- [x] AC-01: `_run_agent_session(..., dry_run=True)` and `fix --mode hitl --dry-run` forward `dry_run=True` into `run_hitl_session` without executing subprocesses.
- [x] AC-02: Existing CLI tests, `./project/governance-check.sh`, and `wellman check` pass.

## Verification

```bash
.venv/bin/python -m pytest -q tests/unit/test_fix_cmd_dry_run.py tests/unit/test_fix_cmd_preserve_ide.py tests/unit/test_auto_target_and_problems.py
./project/governance-check.sh
wellman check
```
