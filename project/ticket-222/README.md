# Ticket 222: Expose AI IDE state and stale state stores in cleanup scans

- **ID**: ticket-222
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-15

## Goal and scope

`fixos cleanup` missed large AI IDE state (`~/.codex` 36G, `~/.qoder` 21G,
`~/.config/Cursor` 32G) because it only measured a few cache subpaths, and the
Docker daemon probe gave up after 5 s on a busy host. Expose each AI IDE root
with a safe-cache vs user-data breakdown as a review-only entry, keep deletion
limited to explicit cache paths, and make the Docker timeout configurable with a
20 s default.

## Acceptance criteria

- [x] AC-01: `scan_ai_ide_state()` discovers Codex, Qoder, Cursor, Windsurf and VS Code roots from XDG/home, classifies cache vs user data, and never deletes anything.
- [x] AC-02: Service scanner reports each AI IDE root as review-only with `safe_cache_mb`, `user_data_mb`, cache/data path lists and no bulk cleanup command.
- [x] AC-03: Docker `docker system df` timeout defaults to 20 s via `FIXOS_DOCKER_TIMEOUT` and still reports an explicit incomplete-measurement warning on timeout.
- [x] AC-04: Unit tests cover classification, threshold filtering, safe cache paths and timeout default without reading the real home directory.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 60/100 |
| Complexity | L |
| Estimated effort | 63 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
