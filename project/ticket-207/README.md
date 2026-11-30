# Ticket 207: Add host autonomy pipeline diagnostics to fixos quick and watch

- **ID**: ticket-207
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2026-11-30

## Goal and scope

Add bounded, LLM-free host autonomy pipeline diagnostics to `fixos`:
- Add `fixos/diagnostics/autonomy_health.py` (`fixos.autonomy-health/v1`) inspecting fleet PR sweep summaries (`~/.local/state/willman/fleet-pr-sweep/`), failed systemd user autonomy units (`systemctl --user`), and shared host CPU budget thresholds (`~/.config/subactor/shared-host-budget*.json`), emitting optional `autonomy.health` URTLog records.
- Add `--autonomy` option to `fixos quick` in `fixos/cli/quick_cmd.py` with both JSON (`snapshot["autonomy"]`) and Polish terminal output.
- Add optional `check_autonomy` integration in `fixos/watch.py` (`WatchDaemon`) to surface autonomy pipeline alerts without duplication.
- Add unit tests in `tests/unit/test_autonomy_health.py` and `tests/unit/test_quick_cmd.py`.

SESSION_EXECUTION_AUTHORIZATION: explicit user request on 2026-11-30 ("kontynuuj, poprawiaj, aby autonomicznie relaizwoac wszystkei scalnia, naprawy, poprawy autonomii"); protected publication only.

## Acceptance criteria

- [x] AC-01: `collect_autonomy_health()` in `fixos/diagnostics/autonomy_health.py` reports PR sweep status (including `stale_ready_over_24h`), failed autonomy systemd user units, and CPU load admission budget status within bounded timeouts, emitting `autonomy.health` URTLog telemetry fail-open.
- [x] AC-02: `fixos quick --autonomy` exposes `"autonomy"` in JSON and renders Polish diagnostics in terminal output; `WatchDaemon(..., check_autonomy=True)` emits de-duplicated alerts for autonomy failures.
- [x] AC-03: Unit tests (`tests/unit/test_autonomy_health.py`, `tests/unit/test_quick_cmd.py`, `tests/unit/test_quick_snapshot.py`, `tests/unit/test_autonomy_phase2.py`), Ruff, `./project/governance-check.sh --base origin/main`, and `wellman check` pass.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
