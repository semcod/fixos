# Ticket 275: Cancel the session alarm when a session ends early

- **ID**: ticket-275
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2027-01-01

## Goal and scope

A session sets an alarm when it is created. If the user refused to send data,
the session ended but the alarm stayed on and later interrupted unrelated work.
This stopped the release of 2.10.0: the alarm of one test ended another test.

## Acceptance criteria

- [x] AC-01: After a refused or failed start no session alarm is pending.

## Authorization

`SESSION_EXECUTION_AUTHORIZATION`: the owner approved releasing fixos 2.10.0 on
2027-01-01; this defect blocked that release.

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
| Estimated effort | 60 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
