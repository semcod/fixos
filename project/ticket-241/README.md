# Ticket 241: Repair test-ubuntu when the kernel.org apt mirror is unreachable

- **ID**: ticket-241
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-19

## Goal and scope

Repair the `test-ubuntu` job: it sends apt only to mirrors.edge.kernel.org,
which does not answer, so `test-summary` blocks every pull request. The owner
asked the agent to execute plan PLF-21851 (#314), step 1
(SESSION_EXECUTION_AUTHORIZATION).

## Acceptance criteria

- [ ] AC-01: The Ubuntu image builds, and `test-ubuntu` and `test-summary` pass on the PR.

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
