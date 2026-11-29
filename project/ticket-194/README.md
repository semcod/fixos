# Ticket 194: Add Linux process-state D-wait and zombie summary to anomalies --processes-only

- **ID**: ticket-194
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-11-29

## Goal and scope

`fixos anomalies --processes-only` reports, read-only and without disk scans, how many tasks are in each state and separates uninterruptible `D` waits (grouped by command and wait channel) from zombies (`semcod/fixos#242`, `PLF-21844`). Full-scan and cleanup contracts are unchanged.

SESSION_EXECUTION_AUTHORIZATION: user request 2026-11-29 ("wykonaj wszystkie zadania zalegle projektu oraz PR"); protected publication only. `ticket-161` keeps `host_anomalies.py`; this ticket does not touch it.

## Acceptance criteria

- [x] AC-01: `--processes-only --json` includes `process_states` with per-state counts, `uninterruptible_d_count`, `zombie_count` and D groups by command and wait channel.
- [x] AC-02: Tests cover D/Z separation, unavailable `/proc`, JSON and text output, and an unchanged full scan.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 52/100 |
| Complexity | M |
| Estimated effort | 54 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
