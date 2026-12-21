# Ticket 248: fix(diagnostics): avoid setting S_IXUSR on regular files in _remove_tree retry

- **ID**: ticket-248
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-21
- **Issue**: #206 (`PLF-21827`)

## Goal and scope

In `fixos/diagnostics/host_anomalies.py`, update `_remove_tree.retry` so `stat.S_IRWXU` is applied only when `stat.S_ISDIR(st_mode)` is true, while regular files (`stat.S_ISREG(st_mode)`) receive only `stat.S_IWUSR` (never `stat.S_IXUSR`). Add deterministic unit test coverage in `tests/unit/test_host_anomalies.py` without `pytest.skip`.

## Acceptance criteria

- [x] AC-01: `_remove_tree.retry` applies `stat.S_IRWXU` only to directories (`S_ISDIR`) and `stat.S_IWUSR` to regular files (`S_ISREG`), skipping symlinks and foreign UIDs.
- [x] AC-02: Deterministic test in `tests/unit/test_host_anomalies.py` verifies retained read-only regular files on failed unlink never gain `S_IXUSR`, while user-owned read-only directories are still removed cleanly.
- [x] AC-03: `pytest -q tests/unit/test_host_anomalies.py`, `./project/governance-check.sh` (`GOV-PASS`), and `wellman check` (`0 errors`) pass.
