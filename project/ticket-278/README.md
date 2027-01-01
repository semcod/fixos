# Ticket 278: Add optional Linux semcod-fixaccess extra for fixos fix auto (FA-11)

- **ID**: ticket-278
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2027-01-01

## Goal and scope

Complete FA-11 from `Semcod-FixAccess-0.1.0-PLAN.md` after PR #364 (`ticket-276`)
merged `fixos fix auto` and `semcod/fixaccess` was published at
`18ec79b1e85b5cb393dc6dd174d26a52bf3a40b1` (`v0.2.0`).

Add an optional Linux-only `access` extra in `pyproject.toml` pinned to that
exact commit SHA so non-Linux platforms and default `fixos` installs are
unaffected while `fixos[access]` installs `semcod-fixaccess`.

## Acceptance criteria

- [x] AC-01: `pyproject.toml` defines `[project.optional-dependencies].access` pinned to `semcod/fixaccess@18ec79b1e85b5cb393dc6dd174d26a52bf3a40b1` with `; sys_platform == 'linux'`.
- [x] AC-02: Default dependencies remain unchanged and wheel metadata builds cleanly.
- [x] AC-03: `tests/test_fix_access_auto.py`, `tests/unit/test_boot_order.py`, and `./project/governance-check.sh` pass.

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
| Estimated effort | 40 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
