# Ticket 225: Use optional ApiFit for read-only FixOS ask diagnostics

- **ID**: ticket-225
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-16

## Goal and scope

Match exact read-only phrases after NL router validation and before generic heuristics. Require agreement with a fixed CLI projection.

SESSION_EXECUTION_AUTHORIZATION: User requested further Semcod integrations of ApiFit for natural-language ask and regression checks.

## Acceptance criteria

- [x] AC-01: The optional ApiFit profile matches sixteen Polish and English diagnostic prompts against eight canonical read-only routes.
- [x] AC-02: Dry runs and ambiguous decisions never dispatch. Only exact host commands can run, without a shell or model. Existing native behavior remains available without the pilot.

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
