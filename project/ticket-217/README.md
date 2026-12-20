# Ticket 217: quick: treat swap, commit and memory pressure as freeze risk and let the watch guard act on swap

- **ID**: ticket-217
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-11

## Goal and scope

`fixos quick` already reported swap percentage, but nothing else that precedes
a freeze, and the autonomous guard ignored swap entirely. Evidence from the
live host during this investigation:

- swap oscillated between 74.7% and 90.8% within minutes;
- `Committed_AS / CommitLimit` was 179% while RAM reported 40.7% used;
- `fixos-guard.service` only ever evaluated disk (`hostguard remediate-storage`
  reported `no_action_needed` while swap was 90% full).

In scope:

- `fixos/diagnostics/quick_snapshot.py`: read `CommitLimit`/`Committed_AS` and
  PSI (`/proc/pressure/{memory,io}`) into `resources.commit` and
  `resources.pressure`, and raise `commit`/`pressure` alerts with
  warning/critical thresholds.
- `fixos/watch.py`: `_maybe_remediate` reacts to critical `swap`, `commit` and
  `pressure` alerts, not only `disk` and `memory`.
- Unit tests for both.

Out of scope: changing existing disk/RAM/CPU thresholds, killing processes, and
journald/oomd/writeback host configuration (twinerd/hostguard ticket-024).

## Acceptance criteria

- [x] AC-01: `resources.commit.percent` and
  `resources.pressure.memory_full_avg10` are measured on Linux and `None` when
  the kernel does not expose them; a missing signal raises no alert.
- [x] AC-02: commit >= 100% raises a critical alert, commit >= 90% a warning;
  PSI memory full avg10 >= 10% raises critical, >= 5% a warning.
- [x] AC-03: the watch guard runs its existing bounded, cooldown-gated
  remediation for critical `swap`/`commit`/`pressure` alerts and never for
  warnings.
- [x] AC-04: `pytest tests/unit/test_quick_snapshot.py
  tests/unit/test_watch_memory_guard.py tests/unit/test_uribus_sink.py` and the
  governance gate pass.
- [x] AC-05: every watch iteration publishes one bounded evaluation to the
  loopback UriBus as `FIXOS_<RESOURCE>_<SEVERITY>` (or `FIXOS_CLEAN`) through
  `proc://uribus/eval/record`, fail-open and opt-in via `FIXOS_URIBUS_URL` /
  `FIXOS_EMIT_URIBUS`.

## Session authorization

SESSION_EXECUTION_AUTHORIZATION: on 2026-12-11 the user asked ("zbadaj co
powoduje tak szybkie zajmowanie zasobów na bazie monag, reflex, hostguard,
fixos i zaktualizuj, popraw projekty, które mają za zadanie chronić PC przed
nagłym zawieszeniem na skutek braku zasobów") for the investigation and for the
protector fixes.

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
