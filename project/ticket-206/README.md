# Ticket 206: Publish fleet PR merge and issue autonomy bottleneck audit

- **ID**: ticket-206
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-11-30

## Goal and scope

Document root-cause forensic evidence explaining why open PRs (`116` fleet-wide, `9` in `semcod/*`) and open issues (`semcod/*`, `subactor/*`, `heyasa/*`, and `semcod/fixos#206` / `ticket-161`) are stalling or blocked in autonomous merge and issue execution pipelines:
- Publish `docs/ANALYSIS/FLEET_AUTONOMY_BOTTLENECKS_AUDIT.md` (`wellmanifest/docs` v2) summarizing OneDev admission fences & single-executor contention, Validator `older than 2 day(s)` skip policy, base-SHA / `project/TICKETS.md` invalidation, unreclaimable `POLICY_DISABLED` foreign leases, workstation CPU overload (`cpu_load_exceeded` / `authorization_horizon_exhausted`), `subactor-coding-agent` `848` fleet denials, Planfile `HTTP 503` rebuild stalls, and `subactor/coding-agent#322`.
- Index the new analysis in `docs/README.md` and synchronize the `S0` `docs/README.md` digest in `.governance/standard-adoption.json`.

SESSION_EXECUTION_AUTHORIZATION: explicit user investigation request on 2026-11-30 ("kontynuuj i zbadaj dlaczego nie sa autonomicznie scalane, dlaczeog sa nie wykonane PR? i pozostałe do zorobienia issues?"); protected publication only.

## Acceptance criteria

- [x] AC-01: `docs/ANALYSIS/FLEET_AUTONOMY_BOTTLENECKS_AUDIT.md` passes `wellmanifest/docs` `--prepare` and `--deliverable --complete` checks (`0` findings), with `docs/README.md` and `.governance/standard-adoption.json` S0 digest synchronized.
- [x] AC-02: `test_standard_adoption_projection.py`, `test_version_parity.py`, and `./project/governance-check.sh --base origin/main` pass cleanly.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
