# Ticket 192: Deduplicate overlapping service roots and fail closed on unknown cleanup scope

- **ID**: ticket-192
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-11-29

## Goal and scope

Independently audit `ServiceDataScanner.SERVICE_PATHS`, risk-group merging, `covered_paths`, and `ServiceCleaner` cleanup command targets (Refs `semcod/fixos#248`, `PLF-21841`), fix reproduced discrepancies and double-counting, and enforce fail-closed validation on unknown or symlinked cleanup targets while keeping Cargo and `/tmp` cleanup unchanged. Authorized by operator request on 2026-11-29 (`SESSION_EXECUTION_AUTHORIZATION`).

### Reproduced audit mapping

| Service / Helper | Measured / Prior Behavior | Cleanup / Fixed Semantics |
| --- | --- | --- |
| `VAGRANT` | Scanned `~/.vagrant.d` + `~/VirtualBox VMs` (owned by `VBOX`) | Scans only `~/.vagrant.d`; VM disks remain solely in protected `VBOX` |
| `FLUTTER` / `DART` | Both scanned `~/.pub-cache` (double-counted in `scan_all_services`) | `~/.pub-cache` owned solely by `DART`; `FLUTTER` scans SDK dirs |
| `VSCODE` | Measured `~/.config/Code/Cache` only; cleanup also deleted `CachedData` | Measures `Cache` + `CachedData` matching `rm -rf` cleanup targets |
| `STEAM` / nested paths / symlinks | Same-tier merge, cross-tier `_merge_by_risk`, symlink aliases, cross-service overlaps double-counted child sizes | Canonical symlink dedup in `scan_service`; same-`st_dev` descendant deduction without double-counting across same-tier, cross-risk, and cross-service merges |
| `BRAVE` / `CHROME` / `STEAM` / `SPOTIFY` / `GENERIC_CACHE` / `UNKNOWN` | Allowed `~/.cache` & `~/.config` bare roots, Brave profile dirs as `SAFE`, unanchored Chrome/Steam paths, or symlink targets | Fail-closed (`""` / `REVIEW`) on bare roots, symlinks, out-of-scope paths, and `ServiceType.UNKNOWN` |

## Acceptance criteria

- [x] AC-01: `ServiceDataScanner` aligns `VAGRANT`/`FLUTTER`/`VSCODE` measured paths with cleanup scope, deduplicates canonical symlink aliases, and deducts same-filesystem nested child sizes across same-tier, cross-risk, and cross-service merges without double-counting.
- [x] AC-02: `ServiceCleaner` fails closed (`""` command / non-safe risk) on bare `~/.cache`/`~/.config` roots, Brave profile directories, unanchored Chrome/Steam/Spotify/discovered-cache paths, symlinks, and `ServiceType.UNKNOWN`, without modifying Cargo or `/tmp`.
- [x] AC-03: Regression tests in `tests/unit/test_service_scanner.py` and `tests/unit/test_service_cleanup.py`, full `pytest -q`, `ruff check`, and `./project/governance-check.sh --base origin/main` pass cleanly.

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
