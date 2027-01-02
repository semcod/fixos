# Ticket 283: Remove superseded program releases that nothing uses

- **ID**: ticket-283
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2027-01-02

## Goal and scope

The owner asked on 2027-01-02 to teach fixos the savings that were done by hand.
A manual removal of 88 old releases freed 14 GB, but it also removed one that a
configuration file of another program named. fixos must find such names first.
Central ticket: PLF-46036.

## Acceptance criteria

- [x] AC-01: A release named by a process, container, unit, file or link stays.
- [x] AC-02: Nothing is removed without one chosen store, and the three newest releases stay.
- [x] AC-03: An incomplete search removes nothing.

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
