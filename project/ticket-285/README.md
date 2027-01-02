# Ticket 285: Scale the free space target of fixos auto with the disk

- **ID**: ticket-285
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2027-01-02

## Goal and scope

The owner asked on 2027-01-02 to teach fixos the savings that were done by hand.
The fixed target of 10 GB let a 1.9 TB disk fill to 99.5% before fixos auto
cleaned anything. Central ticket: PLF-46038.

## Acceptance criteria

- [x] AC-01: The default target grows with the disk within both limits.
- [x] AC-02: An explicit target works as before.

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
