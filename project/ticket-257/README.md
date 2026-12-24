# Ticket 257: Report /tmp inode use and clean finished pytest runs

- **ID**: ticket-257
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-24

## Goal and scope

On 2026-12-24 commands on the owner's host failed with ENOSPC although `/tmp` had
26 GB free: the tmpfs was running out of inodes (82% used after recovery). `fixos quick` did not show
this, and `fixos cleanup --tmp` kept `/tmp/pytest-of-tom` (423,000 files) as a
whole because one recent test run made the directory look fresh.

- `fixos quick` reports inode use of the system and temporary filesystems and warns
  from 75% (critical from 95%).
- `fixos cleanup --tmp` returns finished `pytest-N` runs one by one when the
  parent directory is still in use.

The owner authorized this work and its pull request in the session (2026-12-24).

## Acceptance criteria

- [x] AC-01: Inode use is shown and an alert names the path, the use and a preview command.
- [x] AC-02: Filesystems without an inode limit are not reported.
- [x] AC-03: The three newest runs, runs of live processes, runs with fresh files and
  directories of other users are kept.
- [x] AC-04: Runs with more than 2,000 files can be recognized as finished.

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
