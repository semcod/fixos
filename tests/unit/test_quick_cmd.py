import json

from click.testing import CliRunner

from fixos.cli import quick_cmd


def _snapshot():
    return {
        "$schema": "fixos-quick-snapshot-v1",
        "generated_at": "2026-07-23T10:00:00+02:00",
        "duration_ms": 120,
        "mode": "heuristic-local",
        "context": {
            "distribution": "Test Linux",
            "profile": "developer",
            "tech_stack": ["python"],
        },
        "resources": {
            "cpu": {"percent": 10},
            "memory": {"percent": 20},
            "disk": {"percent": 30, "free_bytes": 1024**3},
            "top_processes": [
                {
                    "pid": 202,
                    "name": "pycharm",
                    "cpu_percent": 325.5,
                    "memory_percent": 21.2,
                }
            ],
        },
        "safe_reclaim": {
            "estimated_max_bytes": 1024**3,
            "measurement_complete": True,
            "items": [],
        },
        "review": [],
        "growth": {
            "status": "baseline_created",
            "message": "Utworzono punkt odniesienia.",
        },
        "alerts": [],
    }


def test_quick_json_is_machine_readable(monkeypatch):
    monkeypatch.setattr(
        "fixos.diagnostics.quick_snapshot.collect_quick_snapshot",
        lambda **kwargs: _snapshot(),
    )

    result = CliRunner().invoke(quick_cmd.quick, ["--json", "--no-save"])

    assert result.exit_code == 0
    assert json.loads(result.output)["mode"] == "heuristic-local"


def test_quick_deep_json_contains_both_stages(monkeypatch):
    monkeypatch.setattr(
        "fixos.diagnostics.quick_snapshot.collect_quick_snapshot",
        lambda **kwargs: _snapshot(),
    )
    monkeypatch.setattr(
        quick_cmd,
        "_run_deep_analysis",
        lambda: {"services_found": 3},
    )

    result = CliRunner().invoke(quick_cmd.quick, ["--json", "--deep"])
    payload = json.loads(result.output)

    assert result.exit_code == 0
    assert payload["quick"]["mode"] == "heuristic-local"
    assert payload["deep_cleanup_plan"]["services_found"] == 3


def test_quick_offers_deep_scan_only_after_fast_result(monkeypatch):
    monkeypatch.setattr(
        "fixos.diagnostics.quick_snapshot.collect_quick_snapshot",
        lambda **kwargs: _snapshot(),
    )
    monkeypatch.setattr(quick_cmd, "_is_interactive_terminal", lambda: True)
    deep_called = []
    monkeypatch.setattr(
        quick_cmd,
        "_run_deep_analysis",
        lambda: deep_called.append(True),
    )

    result = CliRunner().invoke(quick_cmd.quick, [], input="n\n")

    assert result.exit_code == 0
    assert "Wynik w 120 ms" in result.output
    assert "Najbardziej obciążające procesy teraz" in result.output
    assert "pycharm (PID 202): CPU 325.5% · RAM 21.2%" in result.output
    assert "Uruchomić teraz analizę głęboką?" in result.output
    assert deep_called == []


def test_processes_are_shown_without_cpu_or_memory_alerts(monkeypatch):
    monkeypatch.setattr(
        "fixos.diagnostics.quick_snapshot.collect_quick_snapshot",
        lambda **kwargs: _snapshot(),
    )

    result = CliRunner().invoke(quick_cmd.quick, ["--no-save"])

    assert result.exit_code == 0
    assert "Najbardziej obciążające procesy teraz" in result.output


def test_quick_autonomy_renders_pipeline_section_and_json(monkeypatch):
    monkeypatch.setattr(
        "fixos.diagnostics.quick_snapshot.collect_quick_snapshot",
        lambda **kwargs: _snapshot(),
    )
    monkeypatch.setattr(
        "fixos.diagnostics.autonomy_health.collect_autonomy_health",
        lambda: {
            "schema": "fixos.autonomy-health/v1",
            "status": "degraded",
            "pr_sweep": {
                "available": True,
                "total": 119,
                "ready": 4,
                "failing": 79,
                "stale_ready_over_24h": ["urirun-connectors/urirun-connector-router#1 (221h)"],
            },
            "systemd": {"available": True, "failed_units": ["subactor-autonom-user.service"]},
            "host_budget": {
                "configured": True,
                "load_per_cpu": 3.1,
                "max_load_per_cpu": 6.0,
                "admission_blocked": False,
            },
            "alerts": [
                {
                    "resource": "autonomy_pr_sweep",
                    "severity": "warning",
                    "message": "Gotowe PR oczekujące >24h (1).",
                }
            ],
            "recommendations": ["Zweryfikuj PR >24h przez run-local-direct-pr.sh --preflight."],
        },
    )

    text_res = CliRunner().invoke(quick_cmd.quick, ["--autonomy", "--no-save"])
    assert text_res.exit_code == 0, text_res.output
    assert "Potok autonomii: OSTRZEŻENIE" in text_res.output
    assert "119 otwartych · 4 gotowych · 79 błędów" in text_res.output
    assert "subactor-autonom-user.service" in text_res.output

    json_res = CliRunner().invoke(quick_cmd.quick, ["--autonomy", "--json", "--no-save"])
    assert json_res.exit_code == 0, json_res.output
    assert json.loads(json_res.output)["autonomy"]["status"] == "degraded"


def test_quick_skips_deep_prompt_when_non_interactive(monkeypatch):
    from fixos.cli.main import cli

    monkeypatch.setattr(
        "fixos.diagnostics.quick_snapshot.collect_quick_snapshot",
        lambda **kwargs: _snapshot(),
    )
    monkeypatch.setattr(quick_cmd, "_is_interactive_terminal", lambda: True)
    deep_called = []
    monkeypatch.setattr(
        quick_cmd,
        "_run_deep_analysis",
        lambda: deep_called.append(True),
    )

    for flag in ("--no-prompt", "--non-interactive"):
        res = CliRunner().invoke(quick_cmd.quick, [flag, "--no-save"])
        assert res.exit_code == 0, res.output
        assert "Uruchomić teraz analizę głęboką?" not in res.output

    root_res = CliRunner().invoke(cli, ["--no-interactive", "quick", "--no-save"])
    assert root_res.exit_code == 0, root_res.output
    assert "Uruchomić teraz analizę głęboką?" not in root_res.output

    for env_key in ("FIXOS_NO_PROMPT", "FIXOS_NONINTERACTIVE", "NONINTERACTIVE"):
        monkeypatch.setenv(env_key, "1")
        env_res = CliRunner().invoke(quick_cmd.quick, ["--no-save"])
        monkeypatch.delenv(env_key, raising=False)
        assert env_res.exit_code == 0, env_res.output
        assert "Uruchomić teraz analizę głęboką?" not in env_res.output

    assert deep_called == []
