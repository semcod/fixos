# Ticket 252: fix(tests): mock LLMClient in HITL dry-run test for keyless CI

- **ID**: ticket-252
- **Owner**: `agent:antigravity`
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-21

## Goal and scope

Fix the keyless CI regression on `main` where `test_hitl_session_process_turn_propagates_dry_run` constructed a real `LLMClient` without `GEMINI_API_KEY`. Use a deterministic `SimpleNamespace` config and patch `fixos.agent.hitl_session.LLMClient` cleanly.

## Acceptance criteria

- [x] AC-01: `tests/unit/test_hitl_dry_run.py` passes completely with `GEMINI_API_KEY` and all other LLM API keys unset.
- [x] AC-02: `./project/governance-check.sh` and `wellman check` pass with 0 errors.

## Verification

```bash
env -u GEMINI_API_KEY -u GOOGLE_API_KEY -u OPENROUTER_API_KEY -u OPENAI_API_KEY -u ANTHROPIC_API_KEY .venv/bin/python -m pytest -q tests/unit/test_hitl_dry_run.py tests/unit/test_fix_cmd_dry_run.py tests/unit/test_standard_adoption_projection.py
./project/governance-check.sh
wellman check
```
