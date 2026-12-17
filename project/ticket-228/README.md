# Ticket 228: fix(auto): route commit and PSI alerts into memory-pressure remediation

- **ID**: ticket-228
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-17

## Goal and scope

Make `fixos auto` enter the existing memory-pressure remediation path when the
quick snapshot reports critical commit or PSI pressure, not only critical RAM or
swap, without changing candidate safety or automatic-closing opt-in.

## Acceptance criteria

- [ ] AC-01: Critical commit and PSI alerts and thresholds count as critical memory pressure; warning or below-threshold values do not.
- [ ] AC-02: `fixos auto` scans and reports idle high-memory GUI candidates under commit/PSI critical pressure without closing them automatically.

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
