# Ticket 223: Wire stale state-store reporting into fixos cleanup state-old

- **ID**: ticket-223
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-15

## Goal and scope

`fixos cleanup --state-old` only removed `YYYY/MM/DD` partitions, so stale
first-level stores (agent staging copies, run archives) stayed invisible. Wire
`scan_stale_state_stores` into the report as a review-only section and JSON
fields; never auto-select them for deletion.

## Acceptance criteria

- [x] AC-01: `--state-old` JSON includes `stale_stores` and `stale_total_bytes` for large stores older than the retention window.
- [x] AC-02: Text output lists stale non-partitioned stores with size/age and states they are review-only; no deletion path is added.
- [x] AC-03: Unit test covers an old store being reported and a fresh store being excluded.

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
| Estimated effort | 51 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
