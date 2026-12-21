# Ticket 254: docs: replace loopback evidence URIs in HOST_PRESSURE_MAINTENANCE

- **ID**: ticket-254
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
| Estimated effort | 44 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->

## Summary (ticket-254 / PLF-21856)

- Replaces non-compliant `http://127.0.0.1` entries in `docs/ANALYSIS/HOST_PRESSURE_MAINTENANCE.md` frontmatter `evidence` with valid `github://` and `artifact://` references accepted by `wellmanifest/docs` (`68b1ded`).
