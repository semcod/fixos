# Ticket 292: Estimate Docker tiers and use ephemeral images in free-gb cleanup

- **ID**: ticket-292
- **Owner**: agent:claude
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2027-01-02

## Goal and scope

fixos cleanup --free-gb uses ephemeral images and buildx caches, shows Docker estimates in a dry run and says why Docker refused.

## Acceptance criteria

- [x] AC-01: The ladder has tiers for ephemeral images and for the cache of every buildx builder, both within the total time budget.
- [x] AC-02: A dry run changes nothing in Docker and reports estimated bytes and a note for each Docker tier, also in JSON.
- [x] AC-03: A refused image removal shows the last Docker error; a builder without its container gets the docker buildx rm command.
- [x] AC-04: An ephemeral image that a container uses or only names in its arguments or environment stays; unknown references stop the tier.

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
