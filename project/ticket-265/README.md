# Ticket 265: Bump fixos version to 2.9.0

- **ID**: ticket-265
- **Owner**: agent:claude
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-31

## Goal and scope

Set the release version. After the merge, `goal -a` on `main` publishes it. The minor
version rises because there are new commands and options.

## Acceptance criteria

- [x] AC-01: `VERSION` and `pyproject.toml` say 2.9.0 and the suite passes.

## Authorization

`SESSION_EXECUTION_AUTHORIZATION`: the owner approved releasing fixos with
`gpu_stats`, including PyPI, on 2026-12-31.
