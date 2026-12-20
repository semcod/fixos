# Ticket 227: fix(cleanup): bound --free-gb scan with progress and cheap rungs

- **ID**: ticket-227
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-17

## Goal and scope

Make `fixos cleanup --free-gb` bounded and responsive on full hosts: run
cheap deterministic tiers before expensive scans, bound the service-data scan
with a timeout and progress message, and report timeout or scan failure as a
skipped tier instead of hanging.

## Acceptance criteria

- [ ] AC-01: Cheap tiers (tmp, Docker, release caches, privileged tiers when enabled) run before heavy scans.
- [ ] AC-02: A slow service scan is bounded by timeout, reports progress and skips the tier while later tiers continue.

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
