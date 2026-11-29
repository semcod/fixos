# Ticket 201: Harden autonomous session fallback, pressure triage, and URTLog telemetry

- **ID**: ticket-201
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-11-29
- **Authorization**: SESSION_EXECUTION_AUTHORIZATION

## Goal and scope

Eliminate autonomy failure modes in `fixos`:
1. Automatically degrade `AutonomousSession` to local deterministic heuristics on transient `LLMError` (with search unavailable) or repeated malformed JSON responses while preserving immediate `LLMAuthError` stop.
2. Skip launching `run_autonomous_session` when `fixos auto --max-fixes 0` is passed.
3. Add bounded read-only `collect_unresolved_pressure_triage` (`--triage-on-pressure/--no-triage-on-pressure`) under persistent disk pressure and wire canonical `emit_cleanup_summary` URTLog receipts into `fixos auto`.

## Acceptance criteria

- [x] AC-01: Transient `LLMError` and repeated JSON parse failures degrade cleanly to `_process_heuristic_turn()` while `LLMAuthError` stops immediately.
- [x] AC-02: `fixos auto` skips `run_autonomous_session` on `--max-fixes 0`, captures bounded triage when `disk_pressure_remaining` persists, and emits canonical `emit_cleanup_summary` records.
- [x] AC-03: Unit tests, Ruff checks, and `./project/governance-check.sh` pass cleanly.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose and raw command logs are not required delivery output.
