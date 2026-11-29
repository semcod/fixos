# Ticket 199: Integrate bounded Rust large-file scanner with safe fallback

- **ID**: ticket-199
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-11-29
- **Authorization**: SESSION_EXECUTION_AUTHORIZATION

## Goal and scope

Integrate the bounded `fixos-native large-files` (`fixos-scan/v1`) scanner into `fixos/diagnostics/native_scan.py` and `fixos/diagnostics/large_files.py` for `semcod/fixos#245` while keeping read-only semantics, truthful `partial` / `complete` status, hardlink/symlink/mount invariants, and automatic Python fallback on missing, legacy, failing, or non-UTF-8 native scans.

## Acceptance criteria

- [x] AC-01: `probe_native_capabilities` and `scan_large_files_native` verify `fixos-scan/v1`, `"large-files"` support, counter/complete invariants, root containment, and reject non-UTF-8 or incompatible binaries cleanly.
- [x] AC-02: `_inventory_from_native` preserves `analyze_large_files` triage, `os.lstat` re-validation, `backend` reporting, and automatic fallback to Python `_inventory`.
- [x] AC-03: Unit tests, lint, and repository governance gates pass.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose and raw command logs are not required delivery output.
