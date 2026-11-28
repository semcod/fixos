# Ticket 191: Make state-old and projects-old opt-in in fixos auto

- **ID**: ticket-191
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-11-28
- **Related issues**: `semcod/fixos#231`

## Goal and scope

Change `--state-old` and `--projects-old` in `fixos auto` to opt-in (`default=False`) so default autonomous cleanup preserves date-partitioned `~/.local/state` / `~/.local/share` receipts and 7-day-idle project `venv` / `node_modules` artifacts while keeping explicit opt-in (`--state-old`, `--projects-old`) and explicit opt-out (`--no-state-old`, `--no-projects-old`) flags intact.

## Acceptance criteria

- [x] AC-01: Default `fixos auto` sets `clean_state_old=False` and `clean_projects_old=False`, updates `[4/7]` progress heading to list only enabled targets, and supports explicit `--state-old`/`--projects-old` and `--no-state-old`/`--no-projects-old`.
- [x] AC-02: Pass `ruff check` and full `pytest -q`.
- [x] AC-03: Pass `./project/governance-check.sh --base origin/main`.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
