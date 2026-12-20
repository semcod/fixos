# Ticket 233: Report disk pressure independently of the auto free-space target

- **ID**: ticket-233
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-18

## Goal and scope

Represent remaining root disk pressure independently of the requested free-space
target. Attribute observed capacity gains to FixOS only on runs with action.

SESSION_EXECUTION_AUTHORIZATION: The user reported the unattended cleanup result
showing critical disk pressure and reclaimed capacity after a skipped cleanup.

## Acceptance criteria

- [x] AC-01: A met target still skips cleaning and exposes critical disk pressure, with triage when requested.
- [x] AC-02: When the run takes no action, increases in free space remain visible in the before and after measurements and reclaimed capacity is zero.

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
