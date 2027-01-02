# Ticket 284: Show directories whose entries multiply

- **ID**: ticket-284
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2027-01-02

## Goal and scope

The owner asked on 2027-01-02 to teach fixos the savings that were done by hand.
A leak of Chrome profiles added 2400 directories a day for weeks, and sizes alone
did not show it. Central ticket: PLF-46037.

## Acceptance criteria

- [x] AC-01: Abandoned Chrome profiles are found, with their number for each day.
- [x] AC-02: One finished job and slow growth are left out.
- [x] AC-03: The command is read-only and reports what the time limit left out.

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
