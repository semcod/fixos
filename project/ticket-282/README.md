# Ticket 282: Show the size of Docker images when docker system df is too slow

- **ID**: ticket-282
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2027-01-02

## Goal and scope

The owner asked on 2027-01-02 to add to fixos the space savings that it lacked.
With hundreds of volumes `docker system df` exceeds its time limit, so fixos could
not say how much space images hold. Docker reported 74 GB as reclaimable, while
removing all unused images would free about 2 GB.

## Acceptance criteria

- [x] AC-01: The sizes leave out layers that used images share.
- [x] AC-02: Any failure leaves the size unknown.
- [x] AC-03: The list shows both values.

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
