# ticket-258: Add read-only root disk attribution, syslog/journald rotation check, and approval-gated cleanup planner

- **ID**: ticket-258
- **Owner**: agent:coding-agent
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Accepted base**: 1f81d2f67385181dc40ea81a2fa42ed8c0aad897

## Goal and scope

Provide bounded, read-only root disk attribution, syslog/journald rotation
diagnostics, and approval-gated cleanup candidate planning in fixos storage.

SESSION_EXECUTION_AUTHORIZATION: validated native ticket PLF-38852; Willman request 0e315769-ff3f-4d22-ac7b-200e0924f2ff; protected publication only.

## Acceptance criteria

- [x] AC-01: `fixos storage --attribute-root` measures root filesystem usage by major owner and reports partial, permission-denied, timed-out and budget-exhausted scopes without mutating host state.
- [x] AC-02: The rotation report inspects syslog growth plus the effective logrotate and systemd-journald policy, and keeps measured byte attribution separate from reclaimable-space estimates.
- [x] AC-03: Cleanup candidates list the owner, exact paths, effect and approval/service-change flags, and are always returned unexecuted.
- [x] AC-04: `tests/unit/test_root_attribution.py` and `tests/unit/test_storage_cmd.py` cover attribution, partial/timeout status, rotation policy, candidate effects and zero mutation; ruff passes.

## Implementation

- `fixos/diagnostics/root_attribution.py` — bounded, read-only measurement of
  top-level owners and informational sub-owners, filesystem usage, unattributed
  remainder, logrotate/journald policy parsing, syslog rotation history and the
  approval-gated cleanup planner.
- `fixos/cli/storage_cmd.py` — new `--attribute-root` / `--root-attribution`
  flags (with `--root`, `--attribution-max-seconds`,
  `--attribution-max-entries`) rendering table or JSON. Existing large-file
  behaviour is unchanged when the flag is absent.

## Verification (focused, this turn)

```bash
.venv/bin/python -m pytest -q tests/unit/test_root_attribution.py tests/unit/test_storage_cmd.py
# 17 passed

ruff check --no-cache fixos/diagnostics/root_attribution.py \
  fixos/cli/storage_cmd.py tests/unit/test_root_attribution.py \
  tests/unit/test_storage_cmd.py
# All checks passed!
```

The trusted runner performs the authoritative repository and todo2code gates
once after this turn. No deletion, log truncation, service reload or branch
operation was executed here.
