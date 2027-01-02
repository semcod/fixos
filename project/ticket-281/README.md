# Ticket 281: Remove abandoned headless Chrome profiles

- **ID**: ticket-281
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2027-01-02

## Goal and scope

The owner asked on 2027-01-02 to add to fixos the space savings that it lacked.
On one host headless Chrome had left about 7500 directories with 27 GB.
fixos knew only the cache folder by name and did not check for running browsers.

## Acceptance criteria

- [x] AC-01: Profiles older than a day are found in `~/.config` and `~/.cache`.
- [x] AC-02: Profiles in use stay, and nothing is offered when the use is unknown.
- [x] AC-03: Profiles with saved passwords or cookies stay, and links are not followed.
- [x] AC-04: A dry run removes nothing, and a real run checks again.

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
