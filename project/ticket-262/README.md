# Ticket 262: Detect cgroup memory throttling and disk-only swap in host anomalies

- **ID**: ticket-262
- **Owner**: antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-30

## Goal and scope

Add read-only host anomaly detectors in `fixos/diagnostics/host_anomalies.py`:
1. `cgroup-memory-throttle`: detect cgroup v2 directories with explicit `memory.high` / `memory.max` limits experiencing high throttling events (`memory.events`) while host `MemAvailable` remains healthy (>=20%).
2. `swap-without-zram`: detect disk-only swap >=80% full while host `MemAvailable` remains healthy (>=20%) and `/proc/swaps` contains no `/dev/zram*` device.
3. Wire `scan_cgroup_memory_throttling()` into `scan_processes()` so live `fixos anomalies --processes-only --json` (invoked by HostGuard) surfaces these findings automatically without scanning disk trees or breaking existing tests.

## Acceptance criteria

- [x] AC-01: `scan_cgroup_memory_throttling()` is strictly read-only (`removable=False`), bounded (`max_cgroups`), and ignores symlinks.
- [x] AC-02: Emits `cgroup-memory-throttle` for systemd user units and Docker scopes with actionable read-only/advisory commands when host RAM available >= 20%, and suppresses it when host RAM is genuinely scarce (< 20%) or limits are `max`.
- [x] AC-03: Emits `swap-without-zram` when disk swap >= 80%, host RAM >= 20%, and no `/dev/zram*` is active; suppresses when zRAM is active.
- [x] AC-04: `scan_processes()` invokes `scan_cgroup_memory_throttling()` when `cgroup_root` is provided or `proc == Path("/proc")`, keeping fake-`proc` unit tests isolated.
- [x] AC-05: Unit tests pass and `./project/governance-check.sh` succeeds.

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
