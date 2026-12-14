"""Unit tests for the builtin autonomy (Planfile 503) diagnostic plugin and quickfix."""

from __future__ import annotations

import urllib.error
from email.message import Message
from types import SimpleNamespace

from click.testing import CliRunner

from fixos.cli.quickfix_cmd import quickfix
from fixos.plugins.base import Severity
from fixos.plugins.builtin import autonomy
from fixos.plugins.registry import PluginRegistry


def test_autonomy_plugin_detects_planfile_503_and_proposes_docker_restart(monkeypatch):
    monkeypatch.setattr(
        autonomy,
        "probe_planfile_discovery",
        lambda _url: (503, '{"error": "ticket_index_stale"}'),
    )
    monkeypatch.setattr(
        autonomy,
        "find_container_by_port",
        lambda port: "subactor-planfile-central-580-20261213" if port == 18769 else None,
    )

    result = autonomy.Plugin().diagnose()
    assert result.plugin_name == "autonomy"
    assert result.status == Severity.WARNING
    assert len(result.findings) == 1
    finding = result.findings[0]
    assert "503" in finding.title
    assert "ticket_index_stale" in finding.title
    assert finding.command == "docker restart --time 30 subactor-planfile-central-580-20261213"
    assert finding.data["container"] == "subactor-planfile-central-580-20261213"


def test_autonomy_plugin_fails_open_when_healthy_or_unreachable(monkeypatch):
    monkeypatch.setattr(autonomy, "probe_planfile_discovery", lambda _url: (200, "{}"))
    res_ok = autonomy.Plugin().diagnose()
    assert res_ok.status == Severity.OK
    assert res_ok.findings == []

    monkeypatch.setattr(autonomy, "probe_planfile_discovery", lambda _url: (None, ""))
    res_down = autonomy.Plugin().diagnose()
    assert res_down.status == Severity.OK
    assert res_down.findings == []


def test_autonomy_plugin_omits_command_when_container_unresolved(monkeypatch):
    monkeypatch.setattr(
        autonomy,
        "probe_planfile_discovery",
        lambda _url: (503, '{"error": "ticket_index_stale"}'),
    )
    monkeypatch.setattr(autonomy, "find_container_by_port", lambda _port: None)

    result = autonomy.Plugin().diagnose()
    assert result.status == Severity.WARNING
    assert len(result.findings) == 1
    assert result.findings[0].command is None


def test_probe_planfile_discovery_reads_http_error_body(monkeypatch):
    class FakeErr(urllib.error.HTTPError):
        def read(self, *_a):
            return b'{"error": "ticket_index_stale"}'

    def fake_urlopen(_req, timeout=2.0):
        raise FakeErr("http://127.0.0.1:18769/tickets/discovery", 503, "Service Unavailable", Message(), None)

    monkeypatch.setattr(autonomy.urllib.request, "urlopen", fake_urlopen)
    code, body = autonomy.probe_planfile_discovery("http://127.0.0.1:18769/tickets/discovery")
    assert code == 503
    assert "ticket_index_stale" in body


def test_find_container_by_port_validates_container_name(monkeypatch):
    monkeypatch.setattr(
        autonomy.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(
            returncode=0,
            stdout="; rm -rf /\nsubactor-planfile-central-580-20261213\n",
        ),
    )
    assert autonomy.find_container_by_port(18769) == "subactor-planfile-central-580-20261213"


def test_quickfix_executes_autonomy_planfile_restart_with_yes(monkeypatch):
    monkeypatch.setattr(
        autonomy,
        "probe_planfile_discovery",
        lambda _url: (503, '{"error": "ticket_index_stale"}'),
    )
    monkeypatch.setattr(
        autonomy,
        "find_container_by_port",
        lambda _port: "subactor-planfile-central-580-20261213",
    )

    executed = []

    def fake_run(command, **kwargs):
        if isinstance(command, str):
            executed.append(command)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("fixos.cli.quickfix_cmd.subprocess.run", fake_run)

    reg = PluginRegistry()
    reg.discover()
    assert "autonomy" in reg._plugins

    dry = CliRunner().invoke(quickfix, ["-m", "autonomy", "--dry-run"])
    assert dry.exit_code == 0, dry.output
    assert "docker restart --time 30 subactor-planfile-central-580-20261213" in dry.output
    assert executed == []

    applied = CliRunner().invoke(quickfix, ["-m", "autonomy", "--yes"])
    assert applied.exit_code == 0, applied.output
    assert executed == ["docker restart --time 30 subactor-planfile-central-580-20261213"]
