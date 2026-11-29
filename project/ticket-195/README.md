# Ticket 195: Add disk candidate preview and active cache protection to fixos auto

- **ID**: ticket-195
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-11-29

## Goal and scope

`fixos auto` offers a machine-readable preview of the disk-cache candidates it selects and protects, and skips caches that a live process is using (`semcod/fixos#213`, `PLF-21831`). Earlier PRs #255/#256/#257/#258 already cover symlink, mount and uv-data protection; this closes the remaining preview gap.

SESSION_EXECUTION_AUTHORIZATION: user request 2026-11-29 ("wykonaj wszystkie zadania zalegle projektu oraz PR"); protected publication only.

## Acceptance criteria

- [x] AC-01: `fixos auto --dry-run --json` includes `disk_candidates` (`removable` and `protected_active`) captured before any cleanup and deletes nothing.
- [x] AC-02: A cache used by a live process (cwd, executable or command line) is protected; idle caches are still cleaned; `~/.local/share/uv` and project data are never offered.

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
