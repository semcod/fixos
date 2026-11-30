# Ticket 204: Publish native scanner 0.2.0 canary and rollback report and update autonomy docs

- **ID**: ticket-204
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-11-30

## Goal and scope

Close `semcod/fixos#250` (`PLF-21843`) after `semcod/fixos-native#2` merged and `fixos-native 0.2.0` was deployed and verified with gradual read-only canaries and rollback drills:
- Publish compact `wellmanifest/docs` v2 report `docs/ANALYSIS/NATIVE_SCANNER_CANARY_ROLLOUT.md`.
- Update `docs/ANALYSIS/AUTONOMY_LOOP_HARDENING.md` (`version: 2`) with Phase 2 autonomy improvements (`ticket-203` and `fixos-native 0.2.0` rollout).
- Index the new analysis in `docs/README.md`, refresh the `S0` `docs/README.md` digest in `.governance/standard-adoption.json`, and remove completed `#245` / `#250` tracking from `TODO.md`.

SESSION_EXECUTION_AUTHORIZATION: user request 2026-11-30 ("kontynuuj,jakich zmian jescze wymaga autonomia? zaplanuj i wykonaj"); protected publication only.

## Acceptance criteria

- [x] AC-01: `docs/ANALYSIS/NATIVE_SCANNER_CANARY_ROLLOUT.md` and `docs/ANALYSIS/AUTONOMY_LOOP_HARDENING.md` pass `wellmanifest/docs` compact v2 deliverable validation (`0` findings), with `docs/README.md` and `.governance/standard-adoption.json` synchronized.
- [x] AC-02: `test_standard_adoption_projection.py`, `test_version_parity.py`, and `./project/governance-check.sh --base origin/main` pass cleanly.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
