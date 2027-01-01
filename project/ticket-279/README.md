# Ticket 279: Reuse sibling fix* and uncrash adapters and avoid full scan on -s filter

- **ID**: ticket-279
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2027-01-01
- **Authorization**: SESSION_EXECUTION_AUTHORIZATION (human owner request on 2027-01-01: inspect fixos cleanup capabilities and fix it to adapt and reuse sibling libraries, especially `semcod/fix*`, using only `fixos`).

## Goal and scope

1. Add `fixos/diagnostics/sibling_adapters.py` to discover and optionally reuse installed sibling `semcod/fix*` (`fixmem`, `fixswap`, `fixop`, `fixgpu`, `fixaccess`) and `uncrash` libraries without introducing hard runtime dependencies.
2. Reuse `uncrash.diagnostics.audit_pending_snapshots` and `uncrash.store.Store.lock` (plus `retention24h/last-cleanup.json`) to surface verified snapshot retention and safely prune only stale `.pending-*` directories via `fixos cleanup --uncrash-pending`.
3. Expose `fixos cleanup --adapters` (text and `--json`) in `fixos/cli/_cleanup_adapters.py` and wire both flags through `CleanupCliRequest` and `fixos/cli/cleanup_cmd.py`.
4. Fix `ServiceCleaner.get_cleanup_plan(selected_services=...)` so filtering (`fixos cleanup -s uv`) scans only the requested `ServiceType` entries instead of calling `scan_all_services()` and hanging on Docker.

Out of scope (preserved untouched):
- `fixos/cli/_cleanup_space.py` (unassigned delta on `ticket/271-tmp-garbage`).
- `fixos/diagnostics/state_retention.py` and `fixos/diagnostics/storage_rules.py` (unassigned delta on `backup/2026-12-24-fixmem-extraction`).
- Verified `uncrash` snapshot directories managed by `uncrash-retention24h.service`.

## Acceptance criteria

- [x] AC-01: `fixos cleanup --adapters --json` reports availability, versions, CLI paths, and capabilities for `fixmem`, `fixswap`, `fixop`, `fixgpu`, `fixaccess`, and `uncrash` without hard dependencies.
- [x] AC-02: `fixos cleanup --uncrash-pending` reuses `uncrash.diagnostics.audit_pending_snapshots` when available, surfaces `retention24h/last-cleanup.json`, protects verified snapshots and active `.pending-*` directories, and refuses unlocked deletion when `uncrash.store` is unavailable.
- [x] AC-03: `ServiceCleaner.get_cleanup_plan(selected_services=['uv'])` calls `scan_service(ServiceType.UV)` directly without invoking `scan_all_services()` or Docker when `scan_service` exists, while keeping backward compatibility for mock scanners.
