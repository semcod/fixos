# Ticket 293: Shorten tmp retention in free-gb cleanup under inode pressure

- **ID**: ticket-293
- **Owner**: agent:claude
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2027-01-02

## Goal and scope

The free space ladder shortens the /tmp retention when /tmp runs out of inodes, without touching directories with recent files.

## Acceptance criteria

- [x] AC-01: At 85 percent or more of the /tmp inodes the ladder uses a 6 hour retention, at 95 percent or more 2 hours, otherwise 3 days.
- [x] AC-02: With a retention below one day a directory stays when any file inside it is newer than the limit.
- [x] AC-03: The tier name in the report shows the retention that was used.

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
