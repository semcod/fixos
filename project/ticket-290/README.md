# Ticket 290: fixos: add service pinning for --docker-stale-services and total wall-clock budget for --free-gb (PLF-44922)

- **ID**: ticket-290
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2027-01-02

## Goal and scope

Extend pinning and exclusion to `--docker-stale-services` so critical
infrastructure containers (such as `subactor-mfa-broker`) are protected from
stale selection (`--pin-service`, `--unpin-service`, `--list-service-pins`,
`--exclude-service`), and enforce an overall wall-clock budget
(`DEFAULT_FREE_TARGET_BUDGET_SECONDS = 90.0`, configurable via
`--budget-seconds`) for the `fixos cleanup --free-gb` ladder instead of summing
unbounded 30s per-tier scans. Tracked by Planfile `PLF-44922` / `semcod/fixos#383`.

## Acceptance criteria

- [x] AC-01: `--docker-stale-services` supports pinning/excluding critical infrastructure containers (such as `subactor-mfa-broker`).
- [x] AC-02: `fixos cleanup --free-gb` enforces a total wall-clock ladder budget and clamps slow per-tier timeouts to remaining budget.
- [x] AC-03: Targeted pytest suite, `./project/governance-check.sh`, and `wellman check` pass.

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
| Estimated effort | 54 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
