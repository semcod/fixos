# Ticket 193: Publish measured vs cleanup scope and overlap audit report

- **ID**: ticket-193
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-11-29

## Goal and scope

Publish the compact `wellmanifest/docs` v2 analysis deliverable `docs/ANALYSIS/SERVICE_SCOPE_OVERLAP_AUDIT.md` (and index it in `docs/README.md`) documenting the measured vs cleanup scope audit, symlink/mount and overlap deduplication semantics, and verification landed in `semcod/fixos#258` (`ticket-192`), completing and closing `semcod/fixos#248` (`PLF-21841`). Authorized by operator request on 2026-11-29 (`SESSION_EXECUTION_AUTHORIZATION`).

## Acceptance criteria

- [x] AC-01: `docs/ANALYSIS/SERVICE_SCOPE_OVERLAP_AUDIT.md` conforms to `wellmanifest.docs/document/v2` compact limits (`<= 120` lines, `<= 600` words, `<= 12 KiB`), is indexed from `docs/README.md`, and passes `wellmanifest/docs` `check.py` (including `--deliverable`).
- [x] AC-02: `./project/governance-check.sh --base origin/main` passes with 0 errors and 0 warnings.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 48/100 |
| Complexity | M |
| Estimated effort | 47 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
