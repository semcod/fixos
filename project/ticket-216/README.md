# Ticket 216: Detect and stop orphaned desktop session trees with fixos orphans

- **ID**: ticket-216
- **Owner**: agent:cline
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-11

## Goal and scope

On 2026-12-11 the host carried 92 leaked desktop sessions: trees of `Xtigervnc`,
`openbox` and `twinerd-bridge` whose launcher had exited, adopted by the user
manager, 1.9 GiB resident and still growing by about one session a minute. Each one
holds a display number and a port, and nothing ever stops it. `fixos anomalies`
cannot see them: its process rule groups identical command lines, and every leaked
tree has its own display and port. Nor could `fixos` stop anything.

This ticket adds `fixos orphans`:

- report: X-server trees whose launcher is gone, one finding per cgroup unit;
- `--stop --dry-run`: the pid of each session that would be signalled;
- `--stop`: SIGTERM, then SIGKILL after 5 s, for the sessions of the caller only,
  with the identity of every pid checked again before a signal and a receipt written.

A session is offered only when its launcher is gone, systemd does not manage its
unit, it is older than 30 minutes, no process with a live owner uses its display and
nothing in the tree has an established connection. Everything else is reported as
protected together with the reason.

Scope (workstream `application`): `fixos/diagnostics/orphaned_sessions.py`,
`fixos/cli/orphans_cmd.py`, `fixos/cli/main.py`, `fixos/poa_registry.py` (the public
capability registry, which requires an entry for every new CLI command) and
`tests/unit/test_orphaned_sessions.py`.
`fixos anomalies` itself is not changed: ticket-211 holds `anomalies_cmd.py` and
`host_anomalies.py`.

## Acceptance criteria

- [ ] AC-01: Scope is approved by a human owner.
- [x] AC-02: `ruff check` is clean and the new and the existing anomaly tests pass.
- [x] AC-03: On the host with the leak the report names 92 sessions in three
      transient scopes as safe, each with its window manager and bridge, and the
      systemd-managed workspace as protected; the dry run sends no signal.

## Session authorization

SESSION_EXECUTION_AUTHORIZATION: on 2026-12-11 the user asked to stop, within fixos,
the processes that load the host too much and are not needed, to investigate how and
to prepare a fixos update.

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
| Estimated effort | 57 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
