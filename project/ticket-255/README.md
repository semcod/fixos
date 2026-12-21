# Ticket 255: chore(governance): adopt wellmanifest/docs 68b1ded and resolve manifest packaging overlap

- **ID**: ticket-255
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-21

## Goal and scope

To be completed from human-owned input.

## Acceptance criteria

- [ ] AC-01: Scope is approved by a human owner.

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

## Summary (ticket-255 / PLF-21856, PLF-21854)

- Updates `.governance/docs.json` to `wellmanifest/docs` `68b1dedf00b88649ad6fff9e309554d5ee5478d2` (`policy_sha256: 76cbcea7...`).
- Removes duplicate packaging paths (`VERSION`, `setup.py`, `pyproject.toml`) from `coordination.workstreams.governance.ownedPaths` in `.governance/manifest.json` so they remain exclusively owned by `integration`.
- Refreshes the `.governance/manifest.json` digest in `.governance/standard-adoption.json`.
