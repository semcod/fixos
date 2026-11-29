# Ticket 196: Bump fixos version to 2.8.0

- **ID**: ticket-196
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-11-29

## Goal and scope

Bump `fixos` to 2.8.0 (`VERSION`, `pyproject.toml`). The release carries the merged PRs #260 (process-state summary), #261 (disk candidate preview, cache-in-use protection) and the earlier unreleased scanner/cleanup work (#254-#258).

SESSION_EXECUTION_AUTHORIZATION: user request 2026-11-29 ("zrob bump do nowej wersji ... oraz PR"); protected publication only.

## Acceptance criteria

- [x] AC-01: `VERSION` and `pyproject.toml` declare 2.8.0 and `tests/unit/test_version_parity.py` passes.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 40/100 |
| Complexity | M |
| Estimated effort | 43 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
