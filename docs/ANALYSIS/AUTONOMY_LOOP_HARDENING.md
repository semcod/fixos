---
{
  "schema": "wellmanifest.docs/document/v2",
  "id": "autonomy-loop-hardening",
  "kind": "analysis",
  "version": 2,
  "title": "Runtime fallback resilience, OneDev Ruff parity, and autonomous delivery bottlenecks",
  "status": "implemented",
  "owner": "semcod/fixos",
  "scope": "repository",
  "updated": "2026-11-30",
  "source_revision": "d9293232b1c086ff846f1b121c3384213ec9251f",
  "priority": "P1",
  "evidence": [
    "https://github.com/semcod/fixos/pull/267",
    "https://github.com/semcod/fixos/pull/268",
    "https://github.com/semcod/fixos/pull/269",
    "https://github.com/semcod/fixos/issues/250",
    "https://github.com/semcod/fixos-native/pull/2"
  ]
}
---

# Runtime fallback resilience, OneDev Ruff parity, and autonomous delivery bottlenecks

<!-- docs:section summary -->
## Problem Statement and Root Causes

Audit of the `fixos` autonomous loop and its CI/delivery pipeline identified four repository gaps and three external controller constraints limiting unattended recovery:

- **Fragile LLM turn fallback (`fixos/agent/autonomous_session.py`)**: Transient `LLMError` failures with web search disabled and repeated malformed JSON responses could terminate or stall autonomous remediation instead of degrading cleanly to heuristic commands.
- **Unnecessary `max_fixes=0` agent dispatch and silent pressure telemetry (`fixos/cli/fix_cmd.py`)**: Non-interactive callers such as `fixos auto --max-fixes 0` still entered `run_autonomous_session`, `emit_cleanup_summary` had no production caller, and unresolved disk pressure lacked bounded root-cause triage.
- **Local vs OneDev/CI lint rule drift (`pyproject.toml`)**: Omitting explicit `[tool.ruff.lint] select` caused version-dependent rule sets across local `ruff`, GitHub Actions `test (3.12)` (`I001`), and OneDev `0.15.11` (`E4,E7,E9,F`).

<!-- docs:section details -->
## Delivered Remediations and External Controllers

- **Ticket `ticket-201` ([`semcod/fixos#267`](https://github.com/semcod/fixos/pull/267))**:
  - Degraded transient `LLMError` (with search disabled) and `>= 2` consecutive JSON parse failures (`MAX_CONSECUTIVE_PARSE_FAILURES = 2`) in `AutonomousSession` to `_process_heuristic_turn()`, preserving fail-closed stops on `LLMAuthError`.
  - Short-circuited `fixos auto --max-fixes 0` directly to `AgentReport()`, added opt-in `--triage-on-pressure` (`default=False`) invoking `collect_unresolved_pressure_triage()`, and wired `emit_cleanup_summary()` from `auto_cmd`.
- **Ticket `ticket-202` ([`semcod/fixos#268`](https://github.com/semcod/fixos/pull/268))**:
  - Pinned `[tool.ruff] target-version = "py310"` and `[tool.ruff.lint] select = ["E4", "E7", "E9", "F", "I"]` in `pyproject.toml`, keeping local checks aligned with GitHub Actions `test (3.12)` and OneDev containers.
- **Ticket `ticket-203` & `ticket-204` ([`semcod/fixos#269`](https://github.com/semcod/fixos/pull/269), `#250`)**:
  - Deployed `fixos-native 0.2.0` (`semcod/fixos-native#2`) with verified read-only canary parity and rollback drills (`docs/ANALYSIS/NATIVE_SCANNER_CANARY_ROLLOUT.md`), added `run_native_scanner_canary()` / `fixos storage --verify-native`, wired cooldown-bounded `WatchDaemon --auto-remediate` + `urtlog` telemetry, and exposed `YYYY/MM/DD` state-retention escalation (`--state-retention-on-pressure`).
- **Remaining external boundaries**:
  - Host `validator-local-reconcile@.timer` uses load-shedding (`OnUnitInactiveSec=20min`, `RandomizedDelaySec=300s`), `fixos/diagnostics/host_anomalies.py` (`#206`) remains reserved under active foreign lease `ticket-161`, and `#247` awaits explicit owner decision on rescue backups.

<!-- docs:section validation -->
## Verification

- `tests/unit/test_autonomous_resilience.py` and targeted autonomous/cleanup unit tests passed (`70 passed`), verifying `LLMError` and parse-failure heuristic fallback, `LLMAuthError` stop behavior, `--max-fixes 0` bypass, `--triage-on-pressure` opt-in, and `emit_cleanup_summary` calls in `semcod/fixos#267`.
- `ruff check --no-cache` passes with unified `E4, E7, E9, F, I` selection on changed Python modules alongside `test_standard_adoption.py`, `test_version_parity.py`, `check.py --deliverable`, and `./project/governance-check.sh --base origin/main`.

<!-- docs:section risks -->
## Operational Guardrails

- Never weaken `LLMAuthError` termination or expand heuristic execution past `--max-fixes` and denylist guards.
- Keep `--triage-on-pressure` opt-in (`default=False`) so non-interactive `fixos auto` invocations do not perform unbounded home directory scans by default.
- Preserve single-writer lease fencing, exact-head independent Validator approval/merge, and explicit PR serialization across integration work.
