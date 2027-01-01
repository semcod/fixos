# Ticket 277: Read DNS statistics without a password prompt

- **ID**: ticket-277
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2027-01-01

## Goal and scope

`fixos watch` runs the DNS check every 10 minutes. `resolvectl statistics` is
guarded by polkit, so each run opened a password window on the desktop.

## Acceptance criteria

- [x] AC-01: The DNS check never asks for a password.

## Authorization

`SESSION_EXECUTION_AUTHORIZATION`: on 2027-01-01 the owner asked to find the
source of this window and whether it can be eliminated.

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
