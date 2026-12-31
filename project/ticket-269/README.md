# Ticket 269: Remove test leftovers of finished wellman runs

- **ID**: ticket-269
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-31

## Goal and scope

Every `wellman run` keeps a private `tmp` directory. On the owner's computer
25,987 runs held 49 GB, almost all of it test leftovers that fixos did not see.
`fixos run-scratch` lists the leftovers of finished runs older than 7 days, and
`--apply` removes them. Run records and directories with other names stay.

The PR also changes the platform condition in `test_directory_usage.py` to the
one-line form that the Validator accepts; it rejected the form merged in #356.

## Acceptance criteria

- [x] AC-01: Only known test directories of old, finished runs are listed and removed; links are not followed.
- [x] AC-02: The existing tests pass.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 60/100 |
| Complexity | L |
| Estimated effort | 63 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
