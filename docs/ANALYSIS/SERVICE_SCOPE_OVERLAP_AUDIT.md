---
{
  "schema": "wellmanifest.docs/document/v2",
  "id": "service-scope-overlap-audit",
  "kind": "analysis",
  "version": 2,
  "title": "Service measured paths vs cleanup scope and overlapping roots audit",
  "status": "implemented",
  "owner": "semcod/fixos",
  "scope": "repository",
  "updated": "2026-11-29",
  "source_revision": "1c1b240289e4ca21d3588eda766e51d64f045405",
  "priority": "P1",
  "evidence": [
    "https://github.com/semcod/fixos/issues/248",
    "https://github.com/semcod/fixos/pull/254",
    "https://github.com/semcod/fixos/pull/258"
  ]
}
---

# Service measured paths vs cleanup scope and overlapping roots audit

<!-- docs:section summary -->
## Scope and Result

Read-only audit of `fixos/diagnostics/service_scanner.py`, `fixos/diagnostics/service_cleanup.py`, `fixos/diagnostics/cache_discovery.py`, and `fixos/diagnostics/native_scan.py` at `1c1b240289e4ca21d3588eda766e51d64f045405` (`semcod/fixos#248`, `PLF-21841`), coordinated with `ticket-179` (`PR #254`) and separated from active `CARGO` and `/tmp` cleanup work. Zero host files or caches were deleted during audit or verification.

<!-- docs:section details -->
## Measured vs Cleanup Scope and Overlap Semantics

| Service / Helper | Measured Root(s) | Cleanup Target / Behavior | Reproduced Discrepancy & Fix (`PR #258`) |
| --- | --- | --- | --- |
| `VAGRANT` | Was `~/.vagrant.d`, `~/VirtualBox VMs` | `vagrant box prune --force` | Measured protected VM disks owned by `VBOX` -> dropped `~/VirtualBox VMs` |
| `VBOX` | `~/VirtualBox VMs`, `~/.config/VirtualBox` | `""` (`DANGEROUS`, no bulk delete) | Preserved untouched |
| `FLUTTER` / `DART` | `FLUTTER` dropped `~/.pub-cache`; `DART` owns `~/.pub-cache` | `flutter pub cache clean` / `rm -rf ~/.pub-cache` | Both scanned `~/.pub-cache` -> removed `~/.pub-cache` from `FLUTTER` |
| `VSCODE` | Added `~/.config/Code/CachedData` alongside `Cache` and `extensions` | `rm -rf ~/.config/Code/Cache ~/.config/Code/CachedData` | `CachedData` was deleted without being measured -> added `CachedData`; kept `extensions` `DANGEROUS` |
| `CURSOR` / `CHROME` / `NPM` / `GO` | Scoped app/cache roots (`extensions` separated as `DANGEROUS`) | `rm -rf` cache dirs / Chrome `find ... -prune` / `go clean` | `CHROME`/`STEAM` previously built commands without root anchoring -> fail closed `""` outside known roots |
| `CARGO` | `~/.cargo/registry`, `~/.cargo/git` | `rm -rf -- ~/.cargo/registry/cache` | Left untouched per `#248` Cargo separation rule |
| `STEAM` | `~/.local/share/Steam` (`DANGEROUS`) + `shadercache`/`appcache` (`SAFE`) | Only nested `shadercache`/`appcache` inside Steam roots | Parent+child double-counted across risk merge; arbitrary paths allowed -> deducted child bytes and anchored roots |
| `BRAVE` | `~/.cache/BraveSoftware` + profile subcaches | Cache dirs only | Profile dirs were treated as `SAFE` and deleted -> restricted `SAFE`/cleanup to cache roots only |
| `SPOTIFY` | `~/.cache/spotify`, `~/.config/spotify/Data` | Only `~/.cache/spotify/**` | Preserved; symlink targets now fail closed `""` |
| `GENERIC_CACHE` / `ELECTRON` | Additional dirs via `discover_additional_caches` | Non-symlink strict child of `~/.cache`/`~/.config` | Bare `~/.cache` / `~/.config` roots previously passed -> require strict descendant, never root itself |
| `UNKNOWN` | Not scanned | None | Now explicitly fails closed (`""`) in `get_cleanup_command` |

- **Symlinks & mounts**: `measure_python` uses `lstat()`, skips symlinks, deduplicates hardlinks per tree via `(st_dev, st_ino)`, and stops at `st_dev` mount boundaries. `ServiceDataScanner` canonicalizes via `realpath()` in `scan_service`, excludes nested same-tier descendants in `_merge_service_entries`, and deducts nested children in `_merge_by_risk` / `_deduplicate_cross_service_overlaps` only when `_same_filesystem(parent, child)` holds. `_collect_covered_paths` + `path_is_covered` cover both measured and pattern-expanded roots. `ServiceCleaner` fails closed (`""`) on symlinks, bare roots, Brave profiles, unanchored paths, and `ServiceType.UNKNOWN`.

<!-- docs:section validation -->
## Verification

- Code fixes and 9 regression tests landed in [`semcod/fixos#258`](https://github.com/semcod/fixos/pull/258) (`ticket-192`, `1c1b2402`, `1438 passed`, `79` targeted tests passed, `ruff check` clean).

<!-- docs:section risks -->
## Compatibility, Cargo Separation, and Next Step

- Active `CARGO` and `/tmp` cleanup logic remains intentionally untouched; closing `#248` requires no rollback of protected paths (`VBOX`, `extensions`, user profiles), and any future `SERVICE_PATHS` addition must preserve root-anchored non-symlink validation.
