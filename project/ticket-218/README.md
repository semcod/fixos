# Ticket 218: Keep the orphaned session scan portable outside Linux

- **ID**: ticket-218
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-11

## Goal and scope

PR #278 merged the `fixos orphans` command with red platform jobs.
`test (windows-3.12)` failed because the scan and its tests took the page size and the
clock ticks from `os.sysconf`, which Windows does not provide, and `test-fedora`,
`test-ubuntu` and `test-debian` failed because the other-user test assumed a non-root
runner while the suites run as root in the distro containers.

This ticket repairs exactly that, without changing the detection rules or the stop
behaviour:

- the page size, the clock ticks and the owner uid are read through helpers with
  documented fallbacks, and the signal numbers come from module constants that exist
  on every platform (SIGKILL falls back to SIGTERM);
- the other-user test compares against a uid that differs from the running one.

Scope (workstream `application`): `fixos/diagnostics/orphaned_sessions.py`,
`tests/unit/test_orphaned_sessions.py`.

## Acceptance criteria

- [ ] AC-01: Scope is approved by a human owner.
- [x] AC-02: `ruff check` is clean and the orphan tests pass, also under a root runner.
- [x] AC-03: The four platform jobs that were red after #278 pass on this head.

## Session authorization

SESSION_EXECUTION_AUTHORIZATION: on 2026-12-11 the user asked to stop the processes that
load the host too much, to investigate how and to prepare a fixos update. The merged
update left those platform jobs red, so repairing them belongs to the same request.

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
