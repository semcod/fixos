# Ticket 202: Align Ruff lint rules with OneDev and publish autonomy hardening analysis

- **ID**: ticket-202
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-11-30

## Goal and scope

Align `[tool.ruff]` (`target-version = "py310"`) and `[tool.ruff.lint]` (`select = ["E4", "E7", "E9", "F", "I"]`) in `pyproject.toml` so local checks match GitHub Actions and OneDev (`0.15.11`), publish the compact `wellmanifest/docs` v2 analysis `docs/ANALYSIS/AUTONOMY_LOOP_HARDENING.md` covering runtime/CI autonomy hardening (`PR #267` and external controller boundaries), index it in `docs/README.md` with updated S0 digest in `.governance/standard-adoption.json`, and update `TODO.md`.

SESSION_EXECUTION_AUTHORIZATION: user request 2026-11-29 / 2026-11-30 ("zbadaj i spraw, aby było bardziej autonomiczne" / "tak"); protected publication only.

## Acceptance criteria

- [x] AC-01: `[tool.ruff]` and `[tool.ruff.lint]` in `pyproject.toml` align `py310` with `E4, E7, E9, F, I` across local, GitHub Actions, and OneDev runners, and targeted Ruff + parity tests pass.
- [x] AC-02: `docs/ANALYSIS/AUTONOMY_LOOP_HARDENING.md` passes `wellmanifest/docs` `check.py --deliverable`, `docs/README.md` + S0 digest + `TODO.md` are synchronized, and `./project/governance-check.sh --base origin/main` passes.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
