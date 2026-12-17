# Ticket 230: Protect data-like Docker volumes and allow explicit full volume selection

- **ID**: ticket-230
- **Owner**: agent:claude
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2026-12-17

## Goal and scope

SESSION_EXECUTION_AUTHORIZATION: user requested investigating whether fixos
correctly cleans the 88 named Docker volumes (16.72 GB) and repairing it if not.

`fixos cleanup --docker-volumes` listed and sized all 88 unused volumes, and
removal worked, but `_DATA_TOKENS` missed `pgdata`, `_data`, `_ledger`,
`browser` and `clickhouse` names. `--yes` therefore selected durable data
volumes such as `polycell-*_pgdata`, `shs-e2e_ledger` and `deploy_oqllm-data`,
while there was no non-interactive opt-in to intentionally include protected
volumes.

Extend data protection and add an explicit `--include-data` opt-in for
`--docker-volumes --yes`.

## Acceptance criteria

- [x] AC-01: `--yes` protects `pgdata`, `_data`, `_ledger`, `browser` and `clickhouse` volumes and selects only non-data candidates.
- [x] AC-02: `--docker-volumes --yes --include-data` selects all unused volumes, including protected ones; the default remains protected.
- [x] AC-03: Unit tests cover both selection paths and the full suite plus governance gate pass.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 56/100 |
| Complexity | M |
| Estimated effort | 57 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
