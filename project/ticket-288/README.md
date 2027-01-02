# ticket-288: Bound state-retention discovery during pressure triage and report incomplete results in CLI text and JSON

- **ID**: ticket-288
- **Owner**: agent:coding-agent
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION

## Goal and scope

Bound read-only state-retention discovery during fixos auto --triage-on-pressure with time and entry budgets, expose complete vs incomplete state-retention status in JSON and CLI text output, and preserve unbounded deletion safety checks in the separate retention cleanup path.

SESSION_EXECUTION_AUTHORIZATION: validated native ticket PLF-37143; Willman request ffa01893-f4f8-4c56-9128-15b273a30af0; protected publication only.

## Acceptance criteria

- [x] AC-01: A synthetic large or slow state tree reaches a defined time or entry budget and returns a partial result.
- [x] AC-02: CLI text and JSON distinguish an incomplete observation from a complete result containing no candidates.
- [x] AC-03: Tests show that triage performs no deletions and that ordinary retention cleanup keeps its existing behavior.

## Evidence

- `fixos/diagnostics/state_retention.py`: added `scan_state_retention_bounded` plus a shared time/entry `_ScanBudget`; existing `scan_state_retention` and `remove_old_partitions` cleanup path unchanged.
- `fixos/cli/_auto_cleanup.py`: pressure triage now calls the bounded scan and reports `state_retention.status` (`complete` / `partial` / `unavailable`), `entries_scanned`, `budget_exhausted` and `reason`.
- `fixos/cli/fix_cmd.py`: text summary distinguishes an incomplete observation from a complete result with no candidates.
- Focused checks: `.venv/bin/python -m pytest tests/unit/test_state_retention.py tests/unit/test_autonomous_resilience.py -q` -> 23 passed.
