# Ticket 271: Find interrupted pytest removals and large test directories in /tmp

- **ID**: ticket-271
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-31

## Goal and scope

On 2026-12-31 `/tmp/pytest-of-tom` held 84,000 files in 18 `garbage-<uuid>` directories.
pytest renames a finished run this way and removes it at once; an interrupted removal
stays forever. `fixos cleanup --tmp` did not know them. It also skipped every test
directory with more than 2,000 entries, so the largest ones were never listed.

The alert of `fixos quick` also names `fixos flow run storage` (ticket-270), which explains the cause.

The owner requested this work in the session (2026-12-31).

## Acceptance criteria

- [x] AC-01: Interrupted removals older than 15 minutes and large finished test directories are listed.
- [x] AC-02: The existing tests pass.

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
