"""Deterministic unit tests for --dry-run enforcement across HITL paths."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import patch

from fixos.agent import hitl as hitl_mod
from fixos.agent import hitl_session as hitl_session_mod
from fixos.agent import session_handlers as handlers
from fixos.agent.session_core import RemediationAction


def _sample_action(
    finding_ref: str = "F-1",
    *,
    recommended: bool = True,
) -> RemediationAction:
    return RemediationAction(
        finding_ref=finding_ref,
        finding_title="Zapchane logi systemd",
        severity="medium",
        category="storage",
        action_id="vacuum-journal",
        label="Przytnij journald",
        risk="low",
        recommended=recommended,
        commands=("journalctl --vacuum-size=200M",),
        verification=("journalctl --disk-usage",),
        explanation="Zmniejsza rozmiar dziennika bez usuwania aktywnego.",
        affected_targets=("/var/log/journal",),
        evidence=("journal size exceeds threshold",),
    )


def _forbid_run_command(*args, **kwargs):
    raise AssertionError("run_command must not be called in dry-run mode")


def _forbid_execute_prompt(*args, **kwargs):
    raise AssertionError("interactive prompt must not be asked in dry-run mode")


def _extract_receipt(message_content: str) -> dict:
    start = message_content.index("```json\n") + len("```json\n")
    end = message_content.index("\n```", start)
    return json.loads(message_content[start:end])


def test_run_hitl_session_forwards_dry_run_flag():
    cfg = SimpleNamespace(session_timeout=60)
    diagnostics = {"host": "ok"}

    for mod in (hitl_mod, hitl_session_mod):
        with patch.object(mod, "HITLSession") as session_cls:
            mod.run_hitl_session(diagnostics, cfg, show_data=False)
            session_cls.assert_called_once_with(
                diagnostics=diagnostics,
                config=cfg,
                show_data=False,
                dry_run=False,
            )
            session_cls.return_value.run.assert_called_once_with()

            session_cls.reset_mock()
            mod.run_hitl_session(diagnostics, cfg, show_data=False, dry_run=True)
            session_cls.assert_called_once_with(
                diagnostics=diagnostics,
                config=cfg,
                show_data=False,
                dry_run=True,
            )
            session_cls.return_value.run.assert_called_once_with()


def test_run_single_command_dry_run_previews_without_executing_or_prompting():
    with (
        patch.object(handlers, "run_command", side_effect=_forbid_run_command),
        patch.object(
            handlers.io, "ask_execute_prompt", side_effect=_forbid_execute_prompt
        ),
        patch.object(handlers.io, "print_cmd_preview") as preview,
        patch.object(handlers.io, "print_blocked_command") as blocked,
    ):
        result = handlers.run_single_command(
            "systemctl status sshd",
            "sprawdzenie statusu",
            dry_run=True,
        )
        dangerous = handlers.run_single_command(
            "rm -rf /",
            "niebezpieczna komenda",
            dry_run=True,
        )

    preview.assert_called_once_with(
        handlers.elevate_cmd("systemctl status sshd"), "sprawdzenie statusu"
    )
    assert result.ok is False
    assert result.skipped is True
    assert result.returncode == 0
    assert "[DRY-RUN]" in result.stdout

    blocked.assert_called_once()
    assert dangerous.ok is False
    assert dangerous.skipped is False
    assert dangerous.returncode == -99


def test_parse_user_input_dry_run_blocks_execution_for_numbered_tuple_fix():
    fixes = [("df -h", "sprawdź miejsce na dysku")]
    messages: list[dict] = []
    executed = []

    with (
        patch.object(handlers, "run_command", side_effect=_forbid_run_command),
        patch.object(
            handlers.io, "ask_execute_prompt", side_effect=_forbid_execute_prompt
        ),
        patch.object(handlers.io, "print_cmd_preview") as preview,
    ):
        should_continue, was_handled = handlers.parse_user_input(
            "1",
            fixes,
            messages,
            executed,
            None,
            dry_run=True,
        )

    assert should_continue is True
    assert was_handled is True
    preview.assert_called_once_with("df -h", "sprawdź miejsce na dysku")
    assert len(executed) == 1
    assert executed[0].ok is False
    assert executed[0].skipped is True
    assert len(fixes) == 1
    assert "Dry-run preview" in messages[-1]["content"]


def test_parse_user_input_dry_run_blocks_execution_for_remediation_action():
    action = _sample_action("F-21")
    fixes = [action]
    messages: list[dict] = []
    executed = []

    with (
        patch.object(handlers, "run_command", side_effect=_forbid_run_command),
        patch.object(
            handlers.io, "ask_execute_prompt", side_effect=_forbid_execute_prompt
        ),
        patch.object(handlers.io, "print_cmd_preview") as preview,
    ):
        should_continue, was_handled = handlers.parse_user_input(
            "1",
            fixes,
            messages,
            executed,
            None,
            dry_run=True,
        )

    assert should_continue is True
    assert was_handled is True
    assert preview.call_count == 2
    assert len(executed) == 2
    assert all(item.skipped and not item.ok for item in executed)
    assert fixes == [action]

    receipt = _extract_receipt(messages[-1]["content"])
    assert receipt["mode"] == "DRY_RUN"
    assert receipt["outcome"] == "REJECTED"
    assert [step["phase"] for step in receipt["steps"]] == [
        "remediation",
        "verification",
    ]


def test_parse_user_input_dry_run_blocks_execution_for_execute_all_and_direct_bang():
    first = _sample_action("F-10")
    second = _sample_action("F-11")
    fixes = [first, second]
    messages: list[dict] = []
    executed = []

    with (
        patch.object(handlers, "run_command", side_effect=_forbid_run_command),
        patch.object(
            handlers.io, "ask_execute_prompt", side_effect=_forbid_execute_prompt
        ),
        patch.object(handlers.io, "print_cmd_preview") as preview,
    ):
        cont_all, handled_all = handlers.parse_user_input(
            "a",
            fixes,
            messages,
            executed,
            None,
            dry_run=True,
        )
        cont_bang, handled_bang = handlers.parse_user_input(
            "!systemctl status sshd",
            fixes,
            messages,
            executed,
            None,
            dry_run=True,
        )

    assert (cont_all, handled_all) == (True, True)
    assert (cont_bang, handled_bang) == (True, True)
    assert fixes == [first, second]
    assert len(executed) == 5
    assert preview.call_count == 5

    first_receipt = _extract_receipt(messages[0]["content"])
    second_receipt = _extract_receipt(messages[1]["content"])
    assert first_receipt["mode"] == "DRY_RUN"
    assert second_receipt["mode"] == "DRY_RUN"
    assert "User dry-run preview (not executed)" in messages[2]["content"]


def test_hitl_session_process_turn_propagates_dry_run():
    cfg = SimpleNamespace(
        model="test-model",
        provider="gemini",
        session_timeout=60,
        enable_web_search=False,
        serpapi_key=None,
    )
    plan_payload = {
        "schema": "fixos.remediation-plan/v2",
        "mode": "PLAN",
        "findings": [
            {
                "ref": "finding:fixos:journal-vacuum",
                "title": "Zapchany journal",
                "severity": "ERROR",
                "category": "RUNTIME",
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

    with (
        patch.object(hitl_session_mod, "setup_signal_timeout"),
        patch.object(hitl_session_mod, "LLMClient", return_value=fake_llm),
    ):
        session = hitl_session_mod.HITLSession(
            diagnostics={"disk": "ok"},
            config=cfg,
            show_data=False,
            dry_run=True,
        )

    try:
        with (
            patch.object(hitl_session_mod.io, "get_user_input", return_value="1"),
            patch.object(hitl_session_mod.io, "print_thinking"),
            patch.object(hitl_session_mod.io, "clear_thinking"),
            patch.object(hitl_session_mod.io, "print_llm_reply"),
            patch.object(hitl_session_mod.io, "print_action_menu"),
            patch.object(handlers.io, "print_cmd_preview") as preview,
            patch.object(handlers, "run_command", side_effect=_forbid_run_command),
            patch.object(
                handlers.io, "ask_execute_prompt", side_effect=_forbid_execute_prompt
            ),
        ):
            should_continue = session._process_turn()
    finally:
        session._clear_timeout()

    assert should_continue is True
    assert session.dry_run is True
    assert preview.call_count == 2
    assert session._completed_finding_refs == set()
    assert len(session.executed) == 2
    assert all(item.skipped and not item.ok for item in session.executed)


def test_run_single_command_normal_mode_preserves_prompt_and_execution():
    with (
        patch.object(handlers.io, "print_cmd_preview"),
        patch.object(handlers.io, "print_cmd_result"),
        patch.object(handlers.io, "ask_execute_prompt", return_value="n"),
        patch.object(handlers, "run_command", side_effect=_forbid_run_command),
    ):
        skipped_res = handlers.run_single_command(
            "df -h",
            "pominięte",
            dry_run=False,
        )

    assert skipped_res.ok is False
    assert skipped_res.skipped is True
    assert skipped_res.returncode == -1

    with (
        patch.object(handlers.io, "print_cmd_preview"),
        patch.object(handlers.io, "print_cmd_result"),
        patch.object(handlers.io, "ask_execute_prompt", return_value="y"),
        patch.object(
            handlers, "run_command", return_value=(True, "ok-out", "", 0)
        ) as run_cmd,
    ):
        applied_res = handlers.run_single_command(
            "df -h",
            "wykonane",
            dry_run=False,
        )

    run_cmd.assert_called_once()
    assert applied_res.ok is True
    assert applied_res.skipped is False
    assert applied_res.stdout == "ok-out"
