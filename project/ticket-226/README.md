# Ticket 226: feat(auto): add --preserve-ide profile for safe autonomous storage reclaim

- **ID**: ticket-226
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-17

## Goal and scope

Add a `fixos auto --preserve-ide` profile for autonomous storage reclaim: it
disables JetBrains, user-cache, build-cache, projects-old and trash cleanup
while still allowing service-data cleanup (Docker/Ollama/apt), and it preserves
any cleanup flag passed explicitly on the command line.

## Acceptance criteria

- [ ] AC-01: `--preserve-ide` applies the documented cleanup overrides without mutating input state.
- [ ] AC-02: Explicit CLI flags override the profile values and `fixos auto --help` exposes the option.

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
