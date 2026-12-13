"""Orphaned desktop sessions: X-server trees whose launcher is gone.

A workspace script starts an X server (``Xtigervnc``, ``Xvnc``, ``Xvfb``), usually
together with a window manager and a bridge. When the launcher exits without running
its cleanup, the tree is reparented to init and nothing ever stops it. Every leaked
tree holds a display number, a listening port and memory. Rules that group identical
command lines never report them, because each tree has its own display and port.

A session is a candidate only when every safety condition holds: the launcher is
gone, systemd does not manage its unit, it is older than the minimum age, no other
process uses its display and no process of the tree has an established connection.
Stopping is a separate, explicit action: report first, ``--stop --dry-run`` next,
``--stop`` last.
"""

from __future__ import annotations

import json
import os
import re
import signal
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

SCHEMA = "fixos.orphaned-sessions/v1"
RECEIPT_SCHEMA = "fixos.orphaned-session-stop/v1"
FINDING = "orphaned-session"
SESSION_SERVERS = frozenset({"Xtigervnc", "Xvnc", "Xvfb"})
MANAGED_UNIT_SUFFIXES = (".service",)
CONTAINER_UNIT_PREFIXES = ("docker-", "libpod-", "incus-", "lxc-")
DEFAULT_MIN_AGE_SECONDS = 30 * 60
DEFAULT_RECEIPT_DIR = Path("~/.local/state/fixos/receipts")
INIT_COMM = "systemd"
_KIB = 1024
_DISPLAY = re.compile(r"(?:^|\s):(\d+)(?:\s|$)")
_RFB_PORT = re.compile(r"(?:^|\s)-rfbport (\d+)(?:\s|$)")
_SOCKET = re.compile(r"^socket:\[(\d+)\]$")
SIGTERM = signal.SIGTERM
SIGKILL = getattr(signal, "SIGKILL", signal.SIGTERM)


@dataclass
class _Task:
    pid: int
    comm: str
    state: str
    parent: int
    start_ticks: int
    command: str = ""
    unit: str = ""
    display: str | None = None
    resident_bytes: int = 0


def _read_bytes(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError:
        return None


def _parse_stat(raw: bytes, pid: int) -> _Task | None:
    stat = raw.decode("utf-8", "replace")
    comm, _, rest = stat[stat.find("(") + 1 :].rpartition(")")
    fields = rest.split()
    if len(fields) < 20 or not fields[1].isdigit() or not fields[19].isdigit():
        return None
    return _Task(pid, comm, fields[0], int(fields[1]), int(fields[19]))


def _unit(entry: Path) -> str:
    raw = _read_bytes(entry / "cgroup")
    if not raw:
        return ""
    lines = [line for line in raw.decode("utf-8", "replace").splitlines() if line.strip()]
    return lines[-1].split(":", 2)[-1].rsplit("/", 1)[-1] if lines else ""


def _display_of(command: str) -> str | None:
    match = _DISPLAY.search(command)
    return f":{match.group(1)}" if match else None


def _port_of(command: str) -> str | None:
    match = _RFB_PORT.search(command)
    return match.group(1) if match else None


def _targets(command: str, port: str | None) -> bool:
    """True when a bridge command forwards to the given VNC port."""
    if port is None:
        return False
    return re.search(rf"--target\s+\S*:{port}(?:\s|$)", command) is not None


def _display_env(entry: Path) -> str | None:
    raw = _read_bytes(entry / "environ")
    if not raw:
        return None
    for item in raw.split(b"\0"):
        if item.startswith(b"DISPLAY="):
            return item[len(b"DISPLAY=") :].decode("utf-8", "replace") or None
    return None


def _page_size() -> int:
    """Page size from sysconf where it exists; Windows has no sysconf."""
    sysconf = getattr(os, "sysconf", None)
    try:
        return int(sysconf("SC_PAGE_SIZE")) if sysconf is not None else 4096
    except (ValueError, OSError):
        return 4096


def _clock_ticks() -> int:
    sysconf = getattr(os, "sysconf", None)
    try:
        return int(sysconf("SC_CLK_TCK")) if sysconf is not None else 100
    except (ValueError, OSError):
        return 100


def _owner_uid() -> int:
    getuid = getattr(os, "getuid", None)
    return int(getuid()) if getuid is not None else -1


def _resident_bytes(entry: Path) -> int:
    raw = _read_bytes(entry / "statm")
    if not raw:
        return 0
    fields = raw.split()
    if len(fields) < 2 or not fields[1].isdigit():
        return 0
    return int(fields[1]) * _page_size()


def _uid(entry: Path) -> int:
    try:
        return entry.stat().st_uid
    except OSError:
        return -1


def _tasks(proc: Path) -> dict[int, _Task]:
    """Read every visible task with the details needed for the safety conditions."""
    tasks: dict[int, _Task] = {}
    try:
        entries = [entry for entry in proc.iterdir() if entry.name.isdigit()]
    except OSError:
        return tasks
    for entry in entries:
        raw = _read_bytes(entry / "stat")
        task = _parse_stat(raw, int(entry.name)) if raw is not None else None
        if task is None:
            continue
        cmdline = _read_bytes(entry / "cmdline") or b""
        task.command = cmdline.replace(b"\0", b" ").decode("utf-8", "replace").strip()
        task.unit = _unit(entry)
        task.display = _display_env(entry)
        task.resident_bytes = _resident_bytes(entry)
        tasks[task.pid] = task
    return tasks


def _identity(proc: Path, pid: int) -> tuple[int, int] | None:
    """Start time and owner of a live pid, or ``None`` when the process is gone."""
    entry = proc / str(pid)
    raw = _read_bytes(entry / "stat")
    task = _parse_stat(raw, pid) if raw is not None else None
    return (task.start_ticks, _uid(entry)) if task is not None else None


def _established_inodes(proc: Path) -> set[str]:
    """Inodes of ESTABLISHED sockets; a listening port is not a client."""
    inodes: set[str] = set()
    for name in ("net/tcp", "net/tcp6"):
        raw = _read_bytes(proc / name)
        if not raw:
            continue
        for line in raw.decode("ascii", "replace").splitlines()[1:]:
            fields = line.split()
            if len(fields) > 9 and fields[3] == "01":
                inodes.add(fields[9])
    return inodes


def _socket_inodes(entry: Path) -> set[str]:
    inodes: set[str] = set()
    try:
        handles = list((entry / "fd").iterdir())
    except OSError:
        return inodes
    for handle in handles:
        try:
            target = os.readlink(handle)
        except OSError:
            continue
        match = _SOCKET.match(target)
        if match:
            inodes.add(match.group(1))
    return inodes


def _age_text(seconds: int) -> str:
    minutes = max(0, int(seconds)) // 60
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


def _size_text(size: int) -> str:
    if size >= _KIB**3:
        return f"{size / _KIB**3:.1f} GiB"
    if size >= _KIB**2:
        return f"{max(1, round(size / _KIB**2))} MiB"
    return f"{max(1, round(size / _KIB))} KiB"


def _count_text(count: int, one: str, few: str, many: str) -> str:
    if count == 1:
        return f"1 {one}"
    few_applies = 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14
    return f"{count} {few if few_applies else many}"


def _finding(severity: str, subject: str, detail: str, commands: list[str], **evidence) -> dict:
    return {
        "category": FINDING,
        "severity": severity,
        "subject": subject,
        "detail": detail,
        "suggested_commands": commands,
        "removable": False,
        "evidence": evidence,
    }



def _tree(pid: int, children: dict[int, list[int]]) -> list[int]:
    """The pid and every descendant; order follows the process tree, root first."""
    pids = [pid]
    pending = [pid]
    while pending:
        for child in children.get(pending.pop(), ()):
            pids.append(child)
            pending.append(child)
    return pids


def _reparented(task: _Task, tasks: dict[int, _Task]) -> bool:
    """True when the launcher is gone: init, or the user manager, adopted the process."""
    if task.parent == 1:
        return True
    parent = tasks.get(task.parent)
    return parent is not None and parent.comm == INIT_COMM


def scan_orphaned_sessions(
    *,
    proc: Path = Path("/proc"),
    min_age_seconds: int = DEFAULT_MIN_AGE_SECONDS,
    uid: int | None = None,
) -> list[dict]:
    """Report X-server trees whose launcher is gone, one safe finding per cgroup unit."""
    try:
        uptime = float((proc / "uptime").read_text().split()[0])
        ticks = _clock_ticks()
    except (OSError, ValueError, IndexError):
        return []
    owner = _owner_uid() if uid is None else uid
    tasks = _tasks(proc)
    if not tasks:
        return []
    children: dict[int, list[int]] = defaultdict(list)
    display_users: dict[str, set[int]] = defaultdict(set)
    for task in tasks.values():
        children[task.parent].append(task.pid)
        if task.display:
            display_users[task.display].add(task.pid)
    established: set[str] | None = None
    safe: dict[str, list[dict]] = defaultdict(list)
    protected: dict[int, tuple[dict, list[str]]] = {}
    for server in sorted(tasks.values(), key=lambda task: task.pid):
        if server.comm not in SESSION_SERVERS or server.state == "Z":
            continue
        display = _display_of(server.command)
        unit = server.unit
        age = int(uptime - server.start_ticks / ticks)
        reasons: list[str] = []
        if not _reparented(server, tasks):
            reasons.append("launcher-alive")
        if not unit:
            reasons.append("unknown-unit")
        if unit.endswith(MANAGED_UNIT_SUFFIXES) or unit.startswith(CONTAINER_UNIT_PREFIXES):
            reasons.append("managed-unit")
        if _uid(proc / str(server.pid)) != owner:
            reasons.append("other-user")
        if age < min_age_seconds:
            reasons.append("too-young")
        pids = _tree(server.pid, children)
        # The window manager and the bridge are siblings of the server, not its
        # children; once the launcher is gone they are orphans of the same session.
        # A bridge carries the inherited DISPLAY of the desktop, so it is recognised
        # by the VNC port it targets rather than by a display.
        port = _port_of(server.command)
        for root in sorted(
            task.pid
            for task in tasks.values()
            if task.unit == unit
            and _reparented(task, tasks)
            and ((display and task.display == display) or _targets(task.command, port))
        ):
            pids += [pid for pid in _tree(root, children) if pid not in pids]
        if display and display_users.get(display, set()) - set(pids):
            reasons.append("display-in-use")
        if not reasons:
            established = _established_inodes(proc) if established is None else established
            if any(_socket_inodes(proc / str(pid)) & established for pid in pids):
                reasons.append("connected")
        session = {
            "pid": server.pid,
            "comm": server.comm,
            "display": display,
            "age_seconds": age,
            "command": server.command[:160],
            "pids": pids,
            "start_ticks": {pid: tasks[pid].start_ticks for pid in pids if pid in tasks},
            "resident_bytes": sum(tasks[pid].resident_bytes for pid in pids if pid in tasks),
        }
        if reasons:
            protected[server.pid] = (session, reasons)
        else:
            safe[unit].append(session)
    findings = []
    for unit, sessions in sorted(safe.items(), key=lambda item: (-len(item[1]), item[0])):
        oldest = max(session["age_seconds"] for session in sessions)
        size = sum(session["resident_bytes"] for session in sessions)
        findings.append(
            _finding(
                "safe",
                unit,
                _count_text(
                    len(sessions),
                    "osierocona sesja pulpitu",
                    "osierocone sesje pulpitu",
                    "osieroconych sesji pulpitu",
                )
                + f" ({', '.join(sorted({s['comm'] for s in sessions}))}), "
                f"najstarsza {_age_text(oldest)}, {_size_text(size)} pamięci; "
                "twórca zakończony, brak klientów.",
                ["fixos orphans --stop --dry-run"],
                count=len(sessions),
                sessions=sessions,
                oldest_age_seconds=oldest,
                resident_bytes=size,
            )
        )
    if protected:
        by_reason: Counter[str] = Counter(
            reason for _, reasons in protected.values() for reason in reasons
        )
        findings.append(
            _finding(
                "protected",
                "sesje pozostawione bez zmian",
                _count_text(len(protected), "sesja", "sesje", "sesji")
                + " z serwerem X nie zostanie zatrzymanych: "
                + ", ".join(f"{reason} = {count}" for reason, count in sorted(by_reason.items()))
                + ".",
                [],
                by_reason=dict(sorted(by_reason.items())),
                sample_pids=sorted(protected)[:8],
            )
        )
    return findings

def _alive(proc: Path, pids: list[int]) -> list[int]:
    return [pid for pid in pids if _identity(proc, pid) is not None]


def _signal(send, pids: list[int], number: int, result: dict, session: int) -> None:
    for pid in pids:
        try:
            send(pid, number)
        except ProcessLookupError:
            continue
        except PermissionError:
            result["refused"].append({"pid": pid, "session": session, "reason": "permission"})


def _write_receipt(result: dict, receipt_dir: Path | None) -> str | None:
    if receipt_dir is None:
        return None
    directory = Path(receipt_dir).expanduser()
    directory.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    file = directory / f"orphaned-sessions-{stamp}.json"
    file.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return str(file)


def stop_orphaned_sessions(
    findings: list[dict],
    *,
    proc: Path = Path("/proc"),
    receipt_dir: Path | None = DEFAULT_RECEIPT_DIR,
    kill: Callable[[int, int], None] | None = None,
    pause: Callable[[float], None] | None = None,
    grace_seconds: float = 5.0,
    uid: int | None = None,
) -> dict:
    """Terminate the sessions of the ``safe`` findings; protected ones are never touched.

    Every pid is checked again before any signal: it must still exist with the start
    time the scan saw, belong to the caller and not be the caller itself. A process
    that ignores SIGTERM receives SIGKILL after the grace period.
    """
    owner = _owner_uid() if uid is None else uid
    send = kill or os.kill
    wait = pause or time.sleep
    own = {os.getpid(), os.getppid()}
    result: dict = {
        "schema": RECEIPT_SCHEMA,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "stopped": [],
        "refused": [],
        "survived": [],
    }
    for finding in findings:
        if finding.get("category") != FINDING or finding.get("severity") != "safe":
            continue
        for session in finding["evidence"]["sessions"]:
            expected = session["start_ticks"]
            live: list[int] = []
            for pid in session["pids"]:
                identity = _identity(proc, pid)
                if identity is None:
                    continue
                if pid in own or pid <= 1 or identity[1] != owner or identity[0] != expected.get(pid):
                    result["refused"].append(
                        {"pid": pid, "session": session["pid"], "reason": "identity-changed"}
                    )
                    continue
                live.append(pid)
            if not live:
                continue
            signals = ["TERM"]
            _signal(send, live, SIGTERM, result, session["pid"])
            remaining = _alive(proc, live)
            for _ in range(max(1, int(grace_seconds / 0.2))):
                if not remaining:
                    break
                wait(0.2)
                remaining = _alive(proc, remaining)
            if remaining:
                signals.append("KILL")
                _signal(send, remaining, SIGKILL, result, session["pid"])
                wait(0.2)
                remaining = _alive(proc, remaining)
            entry = {
                "pid": session["pid"],
                "display": session["display"],
                "comm": session["comm"],
                "signals": "+".join(signals),
                "processes": len(live),
            }
            result["survived" if remaining else "stopped"].append(entry)
    if result["stopped"] or result["survived"] or result["refused"]:
        receipt = _write_receipt(result, receipt_dir)
        if receipt:
            result["receipt"] = receipt
    return result