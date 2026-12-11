# Ticket 214: lint: sort imports in disk and security builtin plugins

- **ID**: ticket-214
- **Owner**: agent:claude
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-11

## Goal and scope

On PR #276 (ticket-213) the `test (3.12)` job failed its "Lint changed Python
files" step with two I001 findings. The import blocks of
`fixos/plugins/builtin/disk.py` and `security.py` were already unsorted before
that PR. The PR merged anyway. This ticket applies the ruff autofix, so the
import order is the only change.

## Acceptance criteria

- [x] AC-01: `ruff check` is clean for both files and their tests pass.

## Session authorization

SESSION_EXECUTION_AUTHORIZATION: on 2026-12-11 the user asked to improve the
fixos package and merge the changes; this completes ticket-213's CI.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
