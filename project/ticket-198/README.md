# Ticket 198: Publish bounded github inventory and candidate qualification audit report

- **ID**: ticket-198
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-11-29

## Goal and scope

Execute the read-only bounded inventory of the workspace github root (113 entries across 8 batches, plus `fixos-native batch-measure` verification of `autogrammar`, `broxeen`, `cliKVM`, `coboarding`, `digitaltwin-run`) and candidate qualification for `wellmanifest/cammesh` `target/` and `bioxfoundry` ChemOS/lab ZIPs, publishing the compact `wellmanifest/docs` v2 report `docs/ANALYSIS/GITHUB_BOUNDED_INVENTORY_AUDIT.md` (indexed in `docs/README.md` with updated S0 digest in `.governance/standard-adoption.json`) and refreshing `TODO.md` to close `semcod/fixos#246` (`PLF-21836`).

SESSION_EXECUTION_AUTHORIZATION: user request 2026-11-29 ("zrob bump oldo dnowej wersji i wykonaj szwysztkei zadania zalegle projektu oraz PR za pomocą heyasa" / "kontynuuj"); protected publication only.

## Acceptance criteria

- [x] AC-01: Bounded github workspace inventory preserves completeness/error boundaries, qualifies the 5 prior incomplete roots plus `cammesh` and `bioxfoundry` candidates with zero deletions, and `docs/ANALYSIS/GITHUB_BOUNDED_INVENTORY_AUDIT.md` passes `wellmanifest/docs` `check.py --deliverable`.
- [x] AC-02: `./project/governance-check.sh --base origin/main` and standard-adoption/version parity unit tests pass.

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
| Estimated effort | 47 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
