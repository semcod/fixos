---
{
  "schema": "wellmanifest.docs/document/v2",
  "id": "fleet-autonomy-bottlenecks-audit",
  "kind": "analysis",
  "version": 1,
  "title": "Forensic audit of fleet PR merge and autonomous issue execution bottlenecks",
  "status": "implemented",
  "owner": "semcod/fixos",
  "scope": "repository",
  "updated": "2026-11-30",
  "source_revision": "3717a35c8a376aadb0a9e1d6ceb3d12a35477d75",
  "priority": "P1",
  "evidence": [
    "https://github.com/semcod/fixos/issues/206",
    "https://github.com/subactor/coding-agent/issues/322",
    "https://github.com/semcod/planfile/issues/403"
  ]
}
---

# Forensic audit of fleet PR merge and autonomous issue execution bottlenecks

<!-- docs:section summary -->
## Overview of Observed Deadlocks (`2026-11-30`)

Read-only telemetry across the workstation (`fleet-pr-sweep`, `validator-local-reconcile`, `ifuri-onedev`, `subactor-coding-agent`, Willman `projects.sqlite`, `planfile-watchdog`, and `fixos anomalies`) identified two independent bottleneck chains explaining why `116` fleet PRs (`78 FAILING`, `15 NOCHECKS`, `10 READY`, `6 PENDING`, `4 DRAFT`, `3 BLOCKED`) and open GitHub issues (`semcod/fixos#206`, `196+` in `semcod/*`, `200+` in `subactor/*` and `heyasa/*`) remain unfinished:

- **PR Merge Pipeline**: Serial `ifuri-onedev` cutover admission fences (`admission_paused`, `2,400–3,600s`), single-executor serialization (`wellmanifest/new-project#689` ~`30m`), Validator `older than 2 day(s)` skip threshold, `project/TICKETS.md` `.gitattributes` vs GitHub merge conflicts, `POLICY_DISABLED` expired foreign leases, and raw `app/dependabot` PRs lacking ticket artifacts.
- **Issue Execution Pipeline**: Sustained host CPU saturation (`load average: 101.08, 86.20, 76.74` on `16` threads) starving Willman (`cpu_load_exceeded`, `3,932` of `4,261` campaigns `limited`, `68` exhausted on `authorization_horizon_exhausted`), `subactor-coding-agent` admitting `0` of `848` fleet checks (narrow `20`-repo allowlist), Planfile `18769` `HTTP 503` rebuild stalls, and upstream lease-release drift (`subactor/coding-agent#322` blocking `semcod/fixos#206` / `ticket-161`).

<!-- docs:section details -->
## Root Causes and Remediation Ownership

| Category | Verified Signal | Owning Fix Target |
| --- | --- | --- |
| OneDev admission fences & single worker | `admission_paused` (`35m` + `42m+`), `344` repos on `1` executor | `subactor/onedev-agent`: schedule cutovers on idle & add parallel stateless executor lane |
| Stale PR cutoff & base-SHA churn | Reconciler skips `older than 2 day(s)`; merges invalidate sibling `onedev/local-verify` | `subactor/validator-agent` + `wellmanifest/new-project`: ticketed refresh & CI-safe index append |
| Foreign leases & `dependabot` PRs | `semcod/{koru#752,willset#5,mcp#60/#61,redup#39}` locked by `POLICY_DISABLED` / missing `idle_takeover.py`; `mcp#64-#66` & `mcp-manager#22` unticketed | Enable `coordination.idleTakeover` & adopt Dependabot-to-ticket automation (`wellmanifest/new-project`) |
| Workstation CPU starvation | Load `73–101` on `16` CPUs pauses Willman (`cpu_load_exceeded`); `7,191` of `7,283` jobs `blocked` | Stagger `diagit audit --workers 16`, persistent `koru` loops, and OneDev concurrency |
| Narrow worker allowlist & Planfile `503` | `coding-agent` allowlists `20` repos (`semcod/repatch` only in `semcod/*`); `18769` rebuilds `> 2.0s` | `subactor/coding-agent#322`, `semcod/planfile#403`, and expand admitted `manifest.lock.json` fleet |

<!-- docs:section validation -->
## Verification

- Forensic snapshot archived at `.subactor/recovery/fleet-autonomy-bottleneck-audit-20261130/receipt.json` capturing exact counts from `prs-20261130T180352Z.json`, `projects.sqlite`, `subactor-coding-agent` journal, `ifuri-onedev` logs, and `fixos anomalies --processes-only --json`.

<!-- docs:section risks -->
## Operational Guardrails

- Never clear expired `POLICY_DISABLED` leases, run `gh pr merge`, or mutate foreign worktree `ticket-161` without explicit controller handoff or upstream fixes (`subactor/coding-agent#322`).
