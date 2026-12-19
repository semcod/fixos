# Ticket 243: Clean checked service caches when the scan runs out of time

- **ID**: ticket-243
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-19

## Goal and scope

Second part of #312 (after ticket-242): a service cache scan that runs out of
its time still cleans the services already checked. Part of plan PLF-21851,
step 3 (SESSION_EXECUTION_AUTHORIZATION).

## Acceptance criteria

- [ ] AC-01: AC-3 of #312 is met without changing deletion safety checks.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 56/100 |
| Complexity | M |
| Estimated effort | 57 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
