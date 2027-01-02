"""Unit tests for autonomous session fallback, pressure triage, and URTLog telemetry."""

from __future__ import annotations

import json
import os
import time
from types import SimpleNamespace
from unittest.mock import Mock

from click.testing import CliRunner

from fixos.agent.autonomous_session import AutonomousSession
from fixos.cli._auto_cleanup import collect_unresolved_pressure_triage
from fixos.cli.main import cli
from fixos.config import FixOsConfig
from fixos.providers.llm import LLMAuthError, LLMError


def _llm_config(*, api_key: str = "sk-test") -> FixOsConfig:
    return FixOsConfig(
        provider="openai",
        api_key=api_key,
        model="gpt-4o-mini",
        base_url="https://api.openai.com/v1",
        agent_mode="autonomous",
        session_timeout=30,
        show_anonymized_data=False,
        enable_web_search=False,
    )


def _diagnostics_with_action() -> dict:
    return {
        "_run_plugins": False,
        "system": {
            "findings": [
                {
                    "title": "Clean journal",
                    "severity": "warning",
                    "command": "printf heuristic_ran",
                }
            ]
        },
    }


class TestAutonomousSessionFallback:
    def test_transient_llm_error_degrades_to_heuristics_and_keeps_auth_stop(
        self, monkeypatch
    ):
        monkeypatch.setattr(AutonomousSession, "_setup_timeout", lambda self: None)
        monkeypatch.setattr(AutonomousSession, "_clear_timeout", lambda self: None)

        session = AutonomousSession(
            diagnostics=_diagnostics_with_action(),
            config=_llm_config(),
            show_data=False,
            max_fixes=3,
            auto_confirm=True,
            use_llm=True,
        )
        session.llm = SimpleNamespace(chat=Mock(side_effect=LLMError("provider timeout")))
        session._execute_command = Mock(return_value=(True, "ok"))

        report = session.run()
        assert len(report.fixes_applied) == 1
        assert report.fixes_applied[0].command == "printf heuristic_ran"
        assert report.fixes_applied[0].success is True

        auth_session = AutonomousSession(
            diagnostics=_diagnostics_with_action(),
            config=_llm_config(),
            show_data=False,
            max_fixes=3,
            auto_confirm=True,
            use_llm=True,
        )
        auth_session.llm = SimpleNamespace(chat=Mock(side_effect=LLMAuthError("bad key")))
        auth_session._execute_command = Mock(return_value=(True, "ok"))

        auth_report = auth_session.run()
        assert auth_report.fixes_applied == []
        auth_session._execute_command.assert_not_called()

    def test_repeated_invalid_json_degrades_to_heuristics_without_looping(
        self, monkeypatch
    ):
        monkeypatch.setattr(AutonomousSession, "_setup_timeout", lambda self: None)
        monkeypatch.setattr(AutonomousSession, "_clear_timeout", lambda self: None)

        session = AutonomousSession(
            diagnostics=_diagnostics_with_action(),
            config=_llm_config(),
            show_data=False,
            max_fixes=4,
            auto_confirm=True,
            use_llm=True,
        )
        session.llm = SimpleNamespace(chat=Mock(return_value="not valid json"))
        session._execute_command = Mock(return_value=(True, "done"))

        report = session.run()
        assert session.llm.chat.call_count == AutonomousSession.MAX_CONSECUTIVE_PARSE_FAILURES
        assert len(report.fixes_applied) == 1
        assert report.fixes_applied[0].command == "printf heuristic_ran"


class TestFixosAutoResilienceAndTelemetry:
    def test_max_fixes_zero_skips_autonomous_session(self, monkeypatch):
        monkeypatch.setattr(
            "fixos.config.FixOsConfig.load",
            classmethod(lambda cls, **kwargs: _llm_config(api_key="")),
        )
        monkeypatch.setattr(
            "fixos.diagnostics.quick_snapshot.collect_quick_snapshot",
            lambda: {"cpu_percent": 1.0, "memory_percent": 10.0},
        )
        called = Mock(side_effect=AssertionError("must not invoke run_autonomous_session"))
        monkeypatch.setattr("fixos.cli.fix_cmd.run_autonomous_session", called)

        res = CliRunner().invoke(
            cli, ["auto", "--no-disc", "--max-fixes", "0", "--json"]
        )
        assert res.exit_code == 0, res.output
        payload = json.loads(res.stdout)
        assert payload["fixes_applied"] == 0
        called.assert_not_called()

    def test_collect_unresolved_pressure_triage_and_urtlog_telemetry(
        self, monkeypatch, tmp_path
    ):
        sample_file = tmp_path / "blob.bin"
        sample_file.write_bytes(b"0" * 2048)
        monkeypatch.setattr(
            "fixos.diagnostics.process_states.summarize_process_states",
            lambda: {"uninterruptible_d_count": 2, "zombie_count": 1},
        )
        monkeypatch.setattr(
            "fixos.diagnostics.large_files.analyze_large_files",
            lambda roots, **kw: {
                "scan": {
                    "backend": "python",
                    "status": "complete",
                    "entries_scanned": 5,
                    "unique_large_files": 1,
                },
                "process_probe": {
                    "open_deleted_files": 3,
                    "open_deleted_allocated_bytes": 123456,
                },
                "groups": [
                    {
                        "decision": "review",
                        "kind": "other",
                        "location": str(tmp_path),
                        "files": 1,
                        "allocated_bytes": 4096,
                        "reclaim_upper_bound_bytes": 4096,
                    }
                ],
            },
        )
        triage = collect_unresolved_pressure_triage(root=tmp_path)
        assert triage["open_deleted_files"] == 3
        assert triage["uninterruptible_d_count"] == 2
        assert triage["zombie_count"] == 1
        assert triage["top_groups"][0]["decision"] == "review"

        monkeypatch.setenv("FIXOS_URTLOG_STATE_DIR", str(tmp_path / "urt"))
        monkeypatch.delenv("URTLOG_STATE_DIR", raising=False)
        monkeypatch.delenv("FIXOS_URTLOG_API_URL", raising=False)
        monkeypatch.setattr(
            "fixos.config.FixOsConfig.load",
            classmethod(lambda cls, **kwargs: _llm_config(api_key="")),
        )
        monkeypatch.setattr(
            "fixos.diagnostics.quick_snapshot.collect_quick_snapshot",
            lambda: {"cpu_percent": 1.0, "memory_percent": 10.0},
        )
        for fn_name in (
            "_cleanup_tmp",
            "_cleanup_user_cache",
            "_cleanup_jetbrains",
            "_cleanup_build_caches",
            "_cleanup_snap_old",
            "_cleanup_journal",
            "_cleanup_trash",
            "_cleanup_thumbnails",
        ):
            monkeypatch.setattr(f"fixos.cli._cleanup_space.{fn_name}", lambda *a, **k: None)
        monkeypatch.setattr("fixos.cli._auto_cleanup.cleanup_additional_caches", lambda **k: None)
        monkeypatch.setattr("fixos.cli._auto_cleanup.cleanup_docker_builder", lambda **k: None)
        monkeypatch.setattr(
            "fixos.cli._auto_cleanup.collect_unresolved_pressure_triage",
            lambda *a, **k: triage,
        )
        # Simulate critical root disk pressure (>95% used, below 5 GB free target).
        fake_usage = SimpleNamespace(total=100 * 1024**3, used=98 * 1024**3, free=2 * 1024**3)
        monkeypatch.setattr("shutil.disk_usage", lambda _path: fake_usage)

        res = CliRunner().invoke(
            cli,
            [
                "auto",
                "--yes",
                "--free-gb",
                "10",
                "--max-fixes",
                "0",
                "--no-services",
                "--triage-on-pressure",
                "--json",
            ],
        )
        assert res.exit_code == 0, res.output
        payload = json.loads(res.stdout)
        assert payload["status"] == "disk_pressure_remaining"
        assert payload["unresolved_pressure_triage"] == triage
        assert payload["urtlog_emitted"] is True

        # Default (opt-in omitted) and --no-triage-on-pressure both skip triage
        res_skip = CliRunner().invoke(
            cli,
            [
                "auto",
                "--yes",
                "--free-gb",
                "10",
                "--max-fixes",
                "0",
                "--no-services",
                "--json",
            ],
        )
        assert res_skip.exit_code == 0, res_skip.output
        assert json.loads(res_skip.stdout)["unresolved_pressure_triage"] is None

        res_opt_out = CliRunner().invoke(
            cli,
            [
                "auto",
                "--yes",
                "--free-gb",
                "10",
                "--max-fixes",
                "0",
                "--no-services",
                "--no-triage-on-pressure",
                "--json",
            ],
        )
        assert res_opt_out.exit_code == 0, res_opt_out.output
        assert json.loads(res_opt_out.stdout)["unresolved_pressure_triage"] is None

    def test_collect_unresolved_pressure_triage_state_retention_is_read_only(
        self, monkeypatch, tmp_path
    ):
        day = tmp_path / ".local/state/collector/2020/01/01"
        day.mkdir(parents=True)
        stale = day / "old.jsonl"
        stale.write_bytes(b"x" * 4096)
        old = time.time() - 60 * 86400
        for path in (stale, day, day.parent, day.parent.parent):
            os.utime(path, (old, old))
        monkeypatch.setattr(
            "fixos.diagnostics.process_states.summarize_process_states", lambda: {}
        )
        monkeypatch.setattr(
            "fixos.diagnostics.large_files.analyze_large_files",
            lambda roots, **kw: {"scan": {}, "process_probe": {}, "groups": []},
        )

        triage = collect_unresolved_pressure_triage(root=tmp_path)

        assert triage["state_retention"]["status"] == "complete"
        assert triage["reclaimable_state_partition_bytes"] > 0
        assert stale.is_file()
        assert day.is_dir()

    def test_auto_text_distinguishes_partial_from_complete_empty_state_retention(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setenv("FIXOS_URTLOG_STATE_DIR", str(tmp_path / "urt"))
        monkeypatch.delenv("URTLOG_STATE_DIR", raising=False)
        monkeypatch.delenv("FIXOS_URTLOG_API_URL", raising=False)
        monkeypatch.setattr(
            "fixos.config.FixOsConfig.load",
            classmethod(lambda cls, **kwargs: _llm_config(api_key="")),
        )
        monkeypatch.setattr(
            "fixos.diagnostics.quick_snapshot.collect_quick_snapshot",
            lambda: {"cpu_percent": 1.0, "memory_percent": 10.0},
        )
        monkeypatch.setattr(
            "fixos.cli.quick_cmd.render_quick_snapshot", lambda *a, **k: None
        )
        for fn_name in (
            "_cleanup_tmp",
            "_cleanup_user_cache",
            "_cleanup_jetbrains",
            "_cleanup_build_caches",
            "_cleanup_snap_old",
            "_cleanup_journal",
            "_cleanup_trash",
            "_cleanup_thumbnails",
        ):
            monkeypatch.setattr(f"fixos.cli._cleanup_space.{fn_name}", lambda *a, **k: None)
        monkeypatch.setattr("fixos.cli._auto_cleanup.cleanup_additional_caches", lambda **k: None)
        monkeypatch.setattr("fixos.cli._auto_cleanup.cleanup_docker_builder", lambda **k: None)
        fake_usage = SimpleNamespace(total=100 * 1024**3, used=98 * 1024**3, free=2 * 1024**3)
        monkeypatch.setattr("shutil.disk_usage", lambda _path: fake_usage)
        base = {
            "open_deleted_files": 0,
            "open_deleted_allocated_bytes": 0,
            "top_groups": [],
        }
        args = [
            "auto",
            "--yes",
            "--free-gb",
            "10",
            "--max-fixes",
            "0",
            "--no-services",
            "--triage-on-pressure",
        ]

        monkeypatch.setattr(
            "fixos.cli._auto_cleanup.collect_unresolved_pressure_triage",
            lambda *a, **k: {
                **base,
                "state_retention": {
                    "status": "partial",
                    "reason": "entry-budget-exhausted",
                    "reclaimable_bytes": 0,
                },
            },
        )
        partial = CliRunner().invoke(cli, args)
        assert partial.exit_code == 0, partial.output
        assert "obserwacja niepełna" in partial.output
        assert "brak kandydatów" not in partial.output

        monkeypatch.setattr(
            "fixos.cli._auto_cleanup.collect_unresolved_pressure_triage",
            lambda *a, **k: {
                **base,
                "state_retention": {
                    "status": "complete",
                    "reason": None,
                    "reclaimable_bytes": 0,
                },
            },
        )
        complete = CliRunner().invoke(cli, args)
        assert complete.exit_code == 0, complete.output
        assert "brak kandydatów (obserwacja pełna)" in complete.output
