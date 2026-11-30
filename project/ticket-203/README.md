# Ticket 203: Add native scanner canary validator, watch auto-remediation, and state-retention pressure escalation

- **ID**: ticket-203
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-11-30

## Goal and scope

Close the remaining Phase 2 runtime autonomy gaps in `semcod/fixos`:
1. Add `run_native_scanner_canary()` in `fixos/diagnostics/native_scan.py` and `--verify-native` in `fixos storage` (`fixos/cli/storage_cmd.py`) to verify binary SHA-256, `fixos-scan/v1` capabilities, Python reference parity, `FIXOS_NATIVE=off` rollback, and `storage.native_canary` telemetry.
2. Add canonical `watch.alert` / `watch.remediate` telemetry and opt-in cooldown-bounded `--auto-remediate` / `--remediate-cooldown` handling to `WatchDaemon` (`fixos/watch.py`, `fixos/cli/watch_cmd.py`).
3. Report reclaimable `YYYY/MM/DD` state partitions in `collect_unresolved_pressure_triage()` (`fixos/cli/_auto_cleanup.py`) and add opt-in `--state-retention-on-pressure` escalation to `fixos auto` (`fixos/cli/fix_cmd.py`).

SESSION_EXECUTION_AUTHORIZATION: user request 2026-11-30 ("kontynuuj,jakich zmian jescze wymaga autonomia? zaplanuj i wykonaj"); protected publication only.

## Acceptance criteria

- [x] AC-01: `ruff check --no-cache` and unit tests (`test_autonomy_phase2.py`, `test_autonomous_resilience.py`, `test_native_large_files.py`, `test_native_scan.py`, `test_storage_cmd.py`, `test_state_retention.py`) verify native canary/rollback, WatchDaemon urtlog & cooldown, and state-retention pressure escalation without regressions.
- [x] AC-02: `./project/governance-check.sh --base origin/main` passes cleanly.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
