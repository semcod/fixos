# Ticket 267: Keep Docker images that a container names in its command

- **ID**: ticket-267
- **Owner**: agent:claude
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-31

## Goal and scope

SESSION_EXECUTION_AUTHORIZATION from the owner's 2026-12-31 request: use Fixos to review the disk and improve Fixos from
what we learned. The guest image of a OneDev gate disappeared twice. The gate names the image only as an argument, so no
container used it and an image prune could delete it. Fixos ran the same kind of prune in five places.

## Acceptance criteria

- [x] AC-01: Every image prune in Fixos keeps an image that a container names in its command, entrypoint or environment.
- [x] AC-02: Fixos removes no image when Docker does not return these references.
- [x] AC-03: Without such an image, the commands stay the same.

## Not changed

- The removal of temporary qualification tags and of old images that a registry can provide. Both use their own lists.
- The command text that `fixos/diagnostics/disk_analyzer.py` and `_storage_container_mixin.py` suggest to the user.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 64/100 |
| Complexity | L |
| Estimated effort | 66 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
