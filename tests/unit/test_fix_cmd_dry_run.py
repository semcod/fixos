"""Deterministic tests ensuring `fixos fix --dry-run` forwards dry_run to HITL."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import patch

from click.testing import CliRunner

import fixos.agent.hitl_session as hitl_session_mod
import fixos.agent.session_handlers as handlers
from fixos.cli import fix_cmd


def test_run_agent_session_forwards_dry_run_to_hitl():
    cfg = SimpleNamespace(agent_mode="hitl", show_anonymized_data=False)
    data = {"system": "linux"}

    with patch.object(fix_cmd, "run_hitl_session") as hitl_mock:
        fix_cmd._run_agent_session(cfg, data, max_fixes=3, dry_run=True)
        hitl_mock.assert_called_once_with(
            diagnostics=data,
            config=cfg,
            show_data=False,
            dry_run=True,
        )

        hitl_mock.reset_mock()
        fix_cmd._run_agent_session(cfg, data, max_fixes=3)
        hitl_mock.assert_called_once_with(
            diagnostics=data,
            config=cfg,
            show_data=False,
            dry_run=False,
        )


def test_fix_cli_dry_run_hitl_forwards_flag_and_never_executes_commands():
    cfg = SimpleNamespace(
        agent_mode="hitl",
        model="test-model",
        provider="gemini",
        session_timeout=60,
        enable_web_search=False,
        show_anonymized_data=False,
        serpapi_key=None,
        validate=lambda: [],
        summary=lambda: "cfg-summary",
    )
    plan_payload = {
        "schema": "fixos.remediation-plan/v2",
        "mode": "PLAN",
        "findings": [
            {
                "ref": "finding:fixos:cli-dry-run",
                "title": "Przykładowy problem dyskowy",
                "severity": "ERROR",
                "category": "STORAGE",
                "evidence": ["journal exceeded limit"],
                "strategies": [
                    {
                        "id": "vacuum-journal",
                        "label": "Przytnij journald",
                        "risk": "LOW",
                        "recommended": True,
                        "explanation": "Bezpieczne przycięcie starych logów.",
                        "affected_targets": ["/var/log/journal"],
                        "commands": ["journalctl --vacuum-size=200M"],
                        "verification": ["journalctl --disk-usage"],
                    }
                ],
            }
        ],
    }
    llm_reply = f"Analiza gotowa.\n```fixos-remediation\n{json.dumps(plan_payload)}\n```"
    fake_llm = SimpleNamespace(chat=lambda *a, **k: llm_reply, total_tokens=0)

    def _forbid_run_command(*args, **kwargs):
        raise AssertionError("run_command must not execute during CLI --dry-run")

    def _forbid_prompt(*args, **kwargs):
        raise AssertionError("interactive confirm must not prompt during CLI --dry-run")

    with (
        patch.object(fix_cmd.FixOsConfig, "load", return_value=cfg),
        patch.object(fix_cmd, "_collect_diagnostics", return_value={"disk": "ok"}),
        patch.object(hitl_session_mod, "setup_signal_timeout"),
        patch.object(hitl_session_mod, "LLMClient", return_value=fake_llm),
        patch.object(hitl_session_mod.io, "get_user_input", side_effect=["1", "q"]),
        patch.object(hitl_session_mod.io, "print_header", create=True),
        patch.object(hitl_session_mod.io, "print_session_header"),
        patch.object(hitl_session_mod.io, "print_thinking"),
        patch.object(hitl_session_mod.io, "clear_thinking"),
        patch.object(hitl_session_mod.io, "print_llm_reply"),
        patch.object(hitl_session_mod.io, "print_action_menu"),
        patch.object(hitl_session_mod.io, "print_session_summary"),
        patch.object(handlers.io, "print_cmd_preview") as preview,
        patch.object(handlers, "run_command", side_effect=_forbid_run_command),
        patch.object(handlers.io, "ask_execute_prompt", side_effect=_forbid_prompt),
    ):
        result = CliRunner().invoke(
            fix_cmd.fix,
            ["--no-banner", "--mode", "hitl", "--dry-run", "--no-show-data"],
        )

    assert result.exit_code == 0, result.output
    assert preview.call_count == 2
