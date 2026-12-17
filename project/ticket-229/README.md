# Ticket 229: fix(auto): surface service scan warnings in output and JSON

- **ID**: ticket-229
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-17

## Goal and scope

Surface service cleanup plan warnings in `fixos auto` both as visible text and
in the JSON/saved report, so timed-out service scans are not silently dropped.

## Acceptance criteria

- [ ] AC-01: Service scan warnings are echoed in text mode and listed in `service_scan_warnings` in JSON.
- [ ] AC-02: Existing auto cleanup safety, stopping, opt-out, and preview behavior remains green.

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
