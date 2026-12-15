# Ticket 224: Tolerate filesystem block overhead in cache-only AI IDE test

- **ID**: ticket-224
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-15

## Goal and scope

Linux CI measures allocated blocks, so a cache-only AI IDE root has a small
residual `user_data_bytes` from directory metadata even when no user-data paths
exist. Allow one filesystem block of overhead; the risk classification already
uses the absence of user-data paths.

## Acceptance criteria

- [x] AC-01: A cache-only root remains `safe` and tolerates up to one 4 KiB block of residual bytes.
- [x] AC-02: Unit test passes on Linux block accounting without touching production behavior.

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
