# Ticket 210: Autonomy health: detect restart-loop units in user and system scope

- **ID**: ticket-210
- **Owner**: agent:antigravity (idle takeover from `opencode` via `.governance/idle_takeover.py`)
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-11

## Goal and scope

Report autonomy units that systemd keeps restarting, in both the user and the
system manager, so `fixos quick --autonomy` surfaces permanent restart loops
instead of only units whose final state is `failed`. Observed on 2026-12-11:
`subactor-supervisor.service` (472 restarts) and `willman-hub.service`
(393 restarts) were in `activating/auto-restart`, invisible to the previous
`--state=failed` query, while every retry cost CPU and journal volume.

Bound the queries with the existing `timeout`, keep the autonomy unit keyword
filter, and never change unit state.

## Acceptance criteria

- [x] AC-01: User and system `systemctl show *.service` evidence is parsed for
      `NRestarts` with `ActiveState=activating` or `SubState=auto-restart`.
- [x] AC-02: Units outside the autonomy keyword filter are not reported.
- [x] AC-03: A detected loop raises an `autonomy_restart_loop` alert with the
      unit, scope and restart count, and keeps the result bounded.
- [x] AC-04: Timeout/OS errors keep the previous fail-open behaviour
      (`available=false`, `error=timeout`) and never raise.

## Authorization record

- Session execution authorization: operator message "kontynuuj" (2026-12-11),
  continuing the accepted host-load diagnosis and tool-repair objective.
  Source changes are limited to `project/ticket-210/**`,
  `fixos/diagnostics/autonomy_health.py` and
  `tests/unit/test_autonomy_health.py` in the allocated worktree.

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
| Estimated effort | 51 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
