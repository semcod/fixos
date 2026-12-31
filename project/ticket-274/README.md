# Ticket 274: Bump fixos version to 2.10.0

- **ID**: ticket-274
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-31

## Goal and scope

Set the release version. After the merge, `goal -a` on `main` publishes it. The minor
version rises because there are new commands.

## Acceptance criteria

- [x] AC-01: `VERSION` and `pyproject.toml` say 2.10.0 and the suite passes.

## Authorization

`SESSION_EXECUTION_AUTHORIZATION`: the owner approved releasing fixos 2.10.0 on PyPI and GitHub
on 2027-01-01.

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
