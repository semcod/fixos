# Ticket 286: Remove superseded releases during fixos auto

- **ID**: ticket-286
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2027-01-02

## Goal and scope

The owner asked on 2027-01-02 that fixos removes old releases as a part of its
optimization, and not only by a separate command.

## Acceptance criteria

- [x] AC-01: The stage removes only releases older than 30 days that nothing names.
- [x] AC-02: The stage runs only below the free space target, and --no-releases turns it off.
- [x] AC-03: An incomplete search skips the stage.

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
