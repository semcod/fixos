import json
import os
import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner

from fixos.cli import orphans_cmd
from fixos.diagnostics import orphaned_sessions
from fixos.diagnostics.orphaned_sessions import (
    RECEIPT_SCHEMA,
    SCHEMA,
    SIGKILL,
    SIGTERM,
    scan_orphaned_sessions,
    stop_orphaned_sessions,
)

UPTIME = 1_000_000.0
HOUR = 3600
TICKS = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
SCOPE = "vte-spawn-07f2d5d5.scope"
OTHER_SCOPE = "vte-spawn-02b28c71.scope"
INIT_PID = 3355


def _uptime(proc):
    (proc / "uptime").write_text(f"{UPTIME:.2f} 500000.00\n")


def _task(proc, pid, comm, *, parent=1, start=UPTIME - 2 * HOUR, unit=SCOPE, command=None,
          display=None, state="S", resident=1, sockets=()):
    entry = proc / str(pid)
    entry.mkdir(parents=True)
    fields = [state, str(parent), "1", "1", "0", "-1", "4194560", "100", "0", "0", "0",
              "10", "5", "0", "0", "20", "0", "0", "0", str(int(start * TICKS))]
    (entry / "stat").write_text(f"{pid} ({comm}) " + " ".join(fields) + "\n")
    (entry / "cmdline").write_bytes(((command or comm) + "\0").encode())
    if unit is not None:
        (entry / "cgroup").write_text(f"0::/user.slice/user-1000.service/app.slice/{unit}\n")
    (entry / "statm").write_text(f"100 {resident} 50 0 0 0 0\n")
    if display is not None:
        (entry / "environ").write_bytes(f"PATH=/bin\0DISPLAY={display}\0".encode())
    if sockets:
        (entry / "fd").mkdir()
        for inode in sockets:
            (entry / "fd" / str(inode)).symlink_to(f"socket:[{inode}]")
    return entry


def _session(proc, pid, *, display=None, **kwargs):
    """An X server with a window manager and a bridge below it, as the workspace scripts start."""
    display = display or f":{pid}"
    port = 30000 + pid
    parent = kwargs.pop("parent", 1)
    sockets = kwargs.pop("sockets", ())
    kwargs.setdefault("resident", 1)
    _task(proc, pid, "Xtigervnc", display=None, parent=parent,
          command=f"Xtigervnc {display} -geometry 1024x768 -rfbport {port} -localhost", **kwargs)
    _task(proc, pid + 1, "openbox", parent=pid, **kwargs)
    _task(proc, pid + 2, "twinerd-bridge", parent=pid + 1, sockets=sockets, **kwargs)


def _tcp(proc, *lines):
    (proc / "net").mkdir()
    header = "sl local_address rem_address st tx_queue rx_queue tr tm->when retrnsmt uid timeout inode\n"
    (proc / "net" / "tcp").write_text(header + "".join(lines))


def _line(state, inode):
    return f"0: 0100007F:1A2B 0100007F:1A2C {state} 00000000:00000000 00:00000000 00000000 1000 0 {inode}\n"


def test_orphan_in_a_transient_scope_is_safe(tmp_path):
    _uptime(tmp_path)
    _session(tmp_path, 4408, display=":169")

    findings = scan_orphaned_sessions(proc=tmp_path)

    assert len(findings) == 1
    finding = findings[0]
    assert finding["category"] == "orphaned-session"
    assert finding["severity"] == "safe"
    assert finding["subject"] == SCOPE
    assert finding["removable"] is False
    assert finding["suggested_commands"] == ["fixos orphans --stop --dry-run"]
    session = finding["evidence"]["sessions"][0]
    assert session["pids"] == [4408, 4409, 4410]
    assert session["display"] == ":169"
    assert session["age_seconds"] == 2 * HOUR
    assert session["resident_bytes"] == 3 * PAGE
    assert session["start_ticks"] == {4408: int((UPTIME - 2 * HOUR) * TICKS), 4409: session["start_ticks"][4408], 4410: session["start_ticks"][4408]}


def test_reparented_to_the_user_manager_counts_as_orphan(tmp_path):
    _uptime(tmp_path)
    _task(tmp_path, INIT_PID, "systemd", unit="user@1000.service")
    _session(tmp_path, 500, parent=INIT_PID)

    findings = scan_orphaned_sessions(proc=tmp_path)

    assert [f["severity"] for f in findings] == ["safe"]


def test_sessions_are_grouped_per_unit_largest_first(tmp_path):
    _uptime(tmp_path)
    _session(tmp_path, 500)
    _session(tmp_path, 600)
    _session(tmp_path, 700, unit=OTHER_SCOPE)

    findings = scan_orphaned_sessions(proc=tmp_path)

    assert [(f["subject"], f["evidence"]["count"]) for f in findings] == [(SCOPE, 2), (OTHER_SCOPE, 1)]
    assert findings[0]["evidence"]["oldest_age_seconds"] == 2 * HOUR


def test_young_session_is_left_alone_and_explained(tmp_path):
    _uptime(tmp_path)
    _session(tmp_path, 500, start=UPTIME - 60)

    findings = scan_orphaned_sessions(proc=tmp_path)

    assert [f["severity"] for f in findings] == ["protected"]
    assert findings[0]["evidence"]["by_reason"] == {"too-young": 1}
    assert findings[0]["evidence"]["sample_pids"] == [500]
    assert "too-young = 1" in findings[0]["detail"]


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"unit": "twinerd-llm-sessions.service"}, "managed-unit"),
        ({"unit": "docker-035b.scope"}, "managed-unit"),
        ({"parent": 900}, "launcher-alive"),
        ({"unit": None}, "unknown-unit"),
    ],
)
def test_protected_sessions_are_never_offered(tmp_path, kwargs, reason):
    _uptime(tmp_path)
    _task(tmp_path, 900, "bash", unit=SCOPE)  # a live launcher
    _session(tmp_path, 500, **kwargs)

    findings = scan_orphaned_sessions(proc=tmp_path)

    assert [f["severity"] for f in findings] == ["protected"]
    assert reason in findings[0]["evidence"]["by_reason"]


def test_client_with_a_live_owner_protects_the_display(tmp_path):
    _uptime(tmp_path)
    _session(tmp_path, 500, display=":169")
    _task(tmp_path, 900, "bash", unit=SCOPE)  # a live owner of the client
    _task(tmp_path, 777, "chrome", parent=900, display=":169")

    findings = scan_orphaned_sessions(proc=tmp_path)

    assert findings[0]["evidence"]["by_reason"] == {"display-in-use": 1}


def test_sibling_window_manager_and_bridge_join_the_orphaned_session(tmp_path):
    _uptime(tmp_path)
    _task(tmp_path, INIT_PID, "systemd", unit="user@1000.service")
    _task(tmp_path, 500, "Xtigervnc", display=None,
          command="Xtigervnc :169 -rfbport 34659 -localhost")
    _task(tmp_path, 600, "openbox", parent=INIT_PID, display=":169",
          command="openbox --sm-disable")  # a sibling, adopted by the user manager
    _task(tmp_path, 602, "twinerd-bridge", parent=INIT_PID, display=":0",
          command="twinerd-bridge --listen 127.0.0.1:41127 --target 127.0.0.1:34659")
    _task(tmp_path, 603, "twinerd-bridge", parent=INIT_PID, display=":0",
          command="twinerd-bridge --listen 127.0.0.1:41128 --target 127.0.0.1:5998")

    findings = scan_orphaned_sessions(proc=tmp_path)

    assert [f["severity"] for f in findings] == ["safe"]
    session = findings[0]["evidence"]["sessions"][0]
    assert session["pids"] == [500, 600, 602]
    assert session["resident_bytes"] == 3 * PAGE


def test_other_users_session_is_protected(tmp_path, monkeypatch):
    _uptime(tmp_path)
    _session(tmp_path, 500)
    real = orphaned_sessions._uid
    other = os.getuid() + 1 if hasattr(os, "getuid") else 1000
    monkeypatch.setattr(
        orphaned_sessions, "_uid", lambda entry: other if entry.name == "500" else real(entry)
    )

    findings = scan_orphaned_sessions(proc=tmp_path)

    assert findings[0]["evidence"]["by_reason"] == {"other-user": 1}


def test_established_client_on_the_bridge_is_protected(tmp_path):
    _uptime(tmp_path)
    _tcp(tmp_path, _line("01", 777), _line("0A", 778))
    _session(tmp_path, 500, sockets=(777, 778))

    findings = scan_orphaned_sessions(proc=tmp_path)

    assert findings[0]["evidence"]["by_reason"] == {"connected": 1}


def test_listening_port_alone_is_not_a_client(tmp_path):
    _uptime(tmp_path)
    _tcp(tmp_path, _line("0A", 778))
    _session(tmp_path, 500, sockets=(778,))

    assert [f["severity"] for f in scan_orphaned_sessions(proc=tmp_path)] == ["safe"]


def test_non_x_tree_reparented_to_init_is_ignored(tmp_path):
    _uptime(tmp_path)
    _task(tmp_path, 910, "tmux: server", start=UPTIME - 9 * HOUR)

    assert scan_orphaned_sessions(proc=tmp_path) == []


def test_without_proc_nothing_is_reported(tmp_path):
    assert scan_orphaned_sessions(proc=tmp_path / "missing") == []


class _Killer:
    """Records signals and makes the signalled tasks disappear like real ones."""

    def __init__(self, proc, vanish):
        self.proc, self.vanish, self.sent = proc, set(vanish), []

    def __call__(self, pid, number):
        self.sent.append((pid, number))
        if number not in self.vanish:
            return
        entry = self.proc / str(pid)
        for path in sorted(entry.rglob("*"), reverse=True):
            path.unlink() if path.is_symlink() or path.is_file() else path.rmdir()
        entry.rmdir()


def test_stop_terminates_only_the_safe_session_and_writes_a_receipt(tmp_path):
    _uptime(tmp_path)
    _session(tmp_path, 500)
    _session(tmp_path, 700, unit="twinerd-llm-sessions.service")
    findings = scan_orphaned_sessions(proc=tmp_path)
    killer = _Killer(tmp_path, vanish=(SIGTERM,))

    result = stop_orphaned_sessions(
        findings, proc=tmp_path, receipt_dir=tmp_path / "receipts", kill=killer, pause=lambda _: None
    )

    assert [item["pid"] for item in result["stopped"]] == [500]
    assert result["stopped"][0]["signals"] == "TERM"
    assert {pid for pid, _ in killer.sent} == {500, 501, 502}
    assert result["refused"] == [] and result["survived"] == []
    assert json.loads(Path(result["receipt"]).read_text())["schema"] == RECEIPT_SCHEMA
    assert orphaned_sessions._alive(tmp_path, [500, 501, 502]) == []
    assert orphaned_sessions._alive(tmp_path, [700, 701, 702]) == [700, 701, 702]


def test_stop_escalates_to_kill_after_the_grace_period(tmp_path):
    _uptime(tmp_path)
    _session(tmp_path, 500)
    findings = scan_orphaned_sessions(proc=tmp_path)
    killer = _Killer(tmp_path, vanish=(SIGKILL,))

    result = stop_orphaned_sessions(
        findings, proc=tmp_path, receipt_dir=None, kill=killer, pause=lambda _: None, grace_seconds=0.2
    )

    assert result["stopped"][0]["signals"] == "TERM+KILL"
    assert [number for _, number in killer.sent] == [SIGTERM] * 3 + [SIGKILL] * 3
    assert "receipt" not in result


def test_stop_reports_a_process_that_survives_kill(tmp_path):
    _uptime(tmp_path)
    _session(tmp_path, 500)
    findings = scan_orphaned_sessions(proc=tmp_path)
    killer = _Killer(tmp_path, vanish=())

    result = stop_orphaned_sessions(
        findings, proc=tmp_path, receipt_dir=None, kill=killer, pause=lambda _: None, grace_seconds=0.2
    )

    assert [item["pid"] for item in result["survived"]] == [500]
    assert result["stopped"] == []


def test_stop_refuses_a_pid_that_was_reused(tmp_path):
    _uptime(tmp_path)
    _session(tmp_path, 500)
    findings = scan_orphaned_sessions(proc=tmp_path)
    shutil.rmtree(tmp_path / "501")
    _task(tmp_path, 501, "python", parent=1, start=UPTIME - 10)  # another process, same pid
    killer = _Killer(tmp_path, vanish=(SIGTERM,))

    result = stop_orphaned_sessions(
        findings, proc=tmp_path, receipt_dir=None, kill=killer, pause=lambda _: None
    )

    assert result["refused"] == [{"pid": 501, "session": 500, "reason": "identity-changed"}]
    assert 501 not in [pid for pid, _ in killer.sent]
    assert {500, 502} <= {pid for pid, _ in killer.sent}


def _safe_finding(pid=4408):
    return {
        "category": "orphaned-session",
        "severity": "safe",
        "subject": SCOPE,
        "detail": "1 osierocona sesja pulpitu (Xtigervnc)",
        "suggested_commands": ["fixos orphans --stop --dry-run"],
        "removable": False,
        "evidence": {
            "count": 1,
            "sessions": [
                {
                    "pid": pid,
                    "display": ":169",
                    "comm": "Xtigervnc",
                    "pids": [pid, pid + 1],
                    "start_ticks": {},
                }
            ],
        },
    }


def test_cli_is_registered():
    from fixos.cli.main import cli

    result = CliRunner().invoke(cli, ["--help"])

    assert result.exit_code == 0, result.output
    assert "orphans" in result.output


def test_cli_json_report_passes_the_age_threshold(monkeypatch):
    calls = []
    monkeypatch.setattr(
        orphans_cmd, "scan_orphaned_sessions", lambda **kw: calls.append(kw) or [_safe_finding()]
    )

    result = CliRunner().invoke(orphans_cmd.orphans, ["--json", "--min-age-minutes", "5"])

    report = json.loads(result.output)
    assert calls == [{"min_age_seconds": 300}]
    assert report["schema"] == SCHEMA
    assert report["min_age_seconds"] == 300
    assert "stop" not in report and "would_stop" not in report


def test_cli_stop_dry_run_sends_no_signal(monkeypatch):
    monkeypatch.setattr(orphans_cmd, "scan_orphaned_sessions", lambda **kw: [_safe_finding()])
    monkeypatch.setattr(
        orphans_cmd,
        "stop_orphaned_sessions",
        lambda findings: pytest.fail("a dry run must not send signals"),
    )

    result = CliRunner().invoke(orphans_cmd.orphans, ["--stop", "--dry-run"])

    assert result.exit_code == 0, result.output
    assert "[DRY-RUN] SIGTERM pid 4408 (display :169), drzewo: 4408 4409" in result.output


def test_cli_stop_reports_the_outcome(monkeypatch):
    monkeypatch.setattr(orphans_cmd, "scan_orphaned_sessions", lambda **kw: [_safe_finding()])
    outcome = {
        "schema": RECEIPT_SCHEMA,
        "stopped": [
            {"pid": 4408, "display": ":169", "comm": "Xtigervnc", "signals": "TERM", "processes": 2}
        ],
        "survived": [],
        "refused": [],
        "receipt": "/receipts/example.json",
    }
    monkeypatch.setattr(orphans_cmd, "stop_orphaned_sessions", lambda findings: outcome)

    result = CliRunner().invoke(orphans_cmd.orphans, ["--stop"])

    assert result.exit_code == 0, result.output
    assert "zatrzymano: pid 4408" in result.output
    assert "potwierdzenie: /receipts/example.json" in result.output


def test_cli_without_findings_says_so(monkeypatch):
    monkeypatch.setattr(orphans_cmd, "scan_orphaned_sessions", lambda **kw: [])

    result = CliRunner().invoke(orphans_cmd.orphans, [])

    assert "Nie wykryto sesji pulpitu" in result.output
