# Ticket 268: Show which directories fill the disk

- **ID**: ticket-268
- **Owner**: agent:claude
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-31

## Goal and scope

SESSION_EXECUTION_AUTHORIZATION from the owner's 2026-12-31 request: use Fixos to review the disk and improve Fixos from
what we learned. On a disk with 1.9 TB in use, `fixos storage` listed two files. With a limit of 5 million entries it
listed 116 files with 63 GB together, because most of the space holds small files. The cleanup list showed 75 GB for
Cursor, which was the sum of seven programs.

## Acceptance criteria

- [x] AC-01: `fixos dirs` lists the largest directories, also those with many small files, within a time limit.
- [x] AC-02: Parts that were not measured, or only in part, are named, and their sizes are marked as a minimum.
- [x] AC-03: The cleanup list shows each AI IDE directory under its own name.

## Limits

- The command needs `du`, so it does not work on Windows.
- Hard links that lie in two measured parts count twice.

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
