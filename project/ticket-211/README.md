# Ticket 211: Anomalies: bound the full scan and report progress

- **ID**: ticket-211
- **Owner**: agent:antigravity (idle takeover from `opencode` via `.governance/idle_takeover.py`)
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-11

## Goal and scope

Make `fixos anomalies` finish in bounded time on a busy host. Observed on
2026-12-11: the full scan produced no output twice in 300 s because `du` had a
1800 s bound and the staleness walk had none, while the actionable restart-loop
finding needed a single `systemctl` call. Cheap detectors now run first; the
expensive state/IDE measurements share a deadline and name skipped roots.

## Acceptance criteria

- [x] AC-01: State roots not measured before the deadline are reported in
      `scan.skipped` and never guessed as clean or stale.
- [x] AC-02: Cheap findings (restart loops, container logs, processes) are
      returned even when the disk budget is exhausted.
- [x] AC-03: `scan_all` exposes budget, elapsed, complete and skipped metadata;
      the CLI prints progress to a terminal and warns on partial scans.
- [x] AC-04: Removal/protection behavior and the fast `--processes-only` path are
      unchanged.

## Authorization record

- Session execution authorization: operator message "kontynuuj" (2026-12-11),
  continuing the accepted host-load diagnosis and tool-repair objective.
  Source changes are limited to the worktree paths in `intent.json`.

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
