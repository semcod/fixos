# Ticket 240: Remove old Docker images safely despite their date format

- **ID**: ticket-240
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2026-12-19

## Goal and scope

`fixos cleanup --free-gb` never removed an old Docker image, because the zone
name in `CreatedAt` made every date unreadable (issue #311). Repairing only the
date would be unsafe: images built on this computer cannot be pulled again, and
short IDs or names without a tag were not recognized as used by a container.

## Acceptance criteria

- [x] AC-01: Dates such as `+0100 CET` are read independently of the local zone.
- [x] AC-02: Images without a registry digest are kept and counted.
- [x] AC-03: Images with an unreadable date are kept and counted.
- [x] AC-04: Tags, names without a tag, full IDs and short IDs in `docker ps` protect the image.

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
