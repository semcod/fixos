# Ticket 291: Report swap size, timer bursts and scaled zombie counts in quick

- **ID**: ticket-291
- **Owner**: agent:claude
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2027-01-02

## Goal and scope

fixos quick reports high absolute swap use, bursts of user timers, zombies in proportion to all processes, and a short /tmp retention under inode pressure.

## Acceptance criteria

- [x] AC-01: Swap use of 8 GiB or more is a warning and 16 GiB or more is critical, also when the percentage is below its threshold.
- [x] AC-02: Fifty or more systemd user timers fired within five minutes are reported as critical; an unavailable systemctl never fails the snapshot.
- [x] AC-03: Nine zombies in 1500 processes give no alert.
- [x] AC-04: At 85 percent or more of the /tmp inodes the hint names a retention below 24 hours, and the snapshot survives a /tmp without free inodes.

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
