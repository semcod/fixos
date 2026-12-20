# Ticket 242: Keep cleanup --free-gb from waiting on report-only scans

- **ID**: ticket-242
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-19

## Goal and scope

Fix #312: `cleanup --free-gb` waits for a measurement that is only printed, and\nskips service caches when their scan runs out of time. The owner asked the agent\nto execute plan PLF-21851, step 3 (SESSION_EXECUTION_AUTHORIZATION).

## Acceptance criteria

- [ ] AC-01: The review-only measurement has its own time limit and is marked incomplete (#312).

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
