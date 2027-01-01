# Ticket 280: Measure only Cargo registry archive cache in service scans

- **ID**: ticket-280
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2027-01-01

## Goal and scope

Align `ServiceDataScanner.SERVICE_PATHS[ServiceType.CARGO]` with
`ServiceCleaner.get_cleanup_command(ServiceType.CARGO, ...)`: scan only
`~/.cargo/registry/cache` instead of the full `~/.cargo/registry` (`index`,
`src`) and `~/.cargo/git` trees. On this host `fixos cleanup -s cargo --dry-run`
reported `1.10 GB` (`1122.77 MB`) as full safe reclaim even after
`~/.cargo/registry/cache` had already been removed.

## Acceptance criteria

- [x] AC-01: `ServiceType.CARGO` lists only `~/.cargo/registry/cache`, matching `ServiceCleaner`, and ignores `index`, `src`, and `git` when no archive cache exists.
- [x] AC-02: Existing `tests/unit/test_service_cleanup.py`, `tests/unit/test_service_scanner.py`, and `./project/governance-check.sh` pass.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
