"""Host anomalies that ordinary cache cleanup does not see.

Five read-only detectors, each grounded in a failure observed on a shared
build host: a service restarting in a loop, container logs growing without
rotation, large stale directories in tool state stores, regenerable IDE
indexes, and leaked or unreaped processes.

Detectors never mutate. Only :func:`remove_paths` deletes, and only paths that a
fresh scan still reports as removable inside the user's own state roots.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path

from fixos.diagnostics.artifact_store import is_protected_path, measure_tree

SCHEMA = "fixos.host-anomalies/v1"
RECEIPT_SCHEMA = "fixos.host-anomaly-removal/v1"
STATE_ROOTS = (".local/state", ".local/share")
REMOVABLE = frozenset({"stale-state", "ide-index"})
GIB = 1024**3
MIB = 1024**2

Runner = Callable[[Sequence[str]], str]
DU_TIMEOUT_SECONDS = 180
SCAN_BUDGET_SECONDS = 180.0
DEADLINE_CHECK_EVERY = 512
ROTATION_HINT = (
    'dodaj do daemon.json: "log-driver": "json-file", '
    '"log-opts": {"max-size": "50m", "max-file": "3"}'
)


def _run(command: Sequence[str], timeout: float | None = None) -> str:
    """Bounded command; an unavailable tool is an empty observation.

    ``du`` over a multi-hundred-gigabyte state store is the expensive step;
    the per-root bound plus the caller's deadline keeps ``anomalies`` finite.
    """
    bound = (
        timeout
        if timeout is not None
        else (DU_TIMEOUT_SECONDS if command and command[0] == "du" else 60)
    )
    try:
        done = subprocess.run(
            list(command), capture_output=True, text=True, check=False, timeout=bound
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout


def _finding(category, severity, subject, detail, commands=(), **evidence) -> dict:
    return {
        "category": category,
        "severity": severity,
        "subject": str(subject),
        "detail": detail,
        "suggested_commands": list(commands),
        "removable": category in REMOVABLE and severity != "protected",
        "evidence": evidence,
    }


# --- 1. services restarting in a loop ---------------------------------------


def scan_restart_loops(*, run: Runner = _run, min_restarts: int = 50) -> list[dict]:
    """Units that systemd keeps restarting; each start costs CPU and log volume."""
    findings = []
    for scope in ("system", "user"):
        flag = ["--user"] if scope == "user" else []
        output = run(
            ["systemctl", *flag, "show", "*.service", "--no-pager"]
            + ["-p", "Id", "-p", "NRestarts", "-p", "ActiveState", "-p", "SubState"]
        )
        for block in output.split("\n\n"):
            unit = dict(
                line.split("=", 1) for line in block.splitlines() if "=" in line
            )
            try:
                restarts = int(unit.get("NRestarts", "0"))
            except ValueError:
                continue
            if restarts < min_restarts or not unit.get("Id"):
                continue
            looping = unit.get("SubState") == "auto-restart" or (
                unit.get("ActiveState") == "activating"
            )
            if not looping and restarts < min_restarts * 10:
                continue
            ctl = " ".join(["systemctl", *flag])
            findings.append(
                _finding(
                    "restart-loop",
                    "high" if looping else "medium",
                    unit["Id"],
                    f"{restarts} restartów, stan {unit.get('ActiveState')}/"
                    f"{unit.get('SubState')} ({scope}).",
                    [
                        " ".join(["journalctl", *flag, "-u", unit["Id"]])
                        + " -n 50 --no-pager",
                        f"{ctl} disable --now {unit['Id']}",
                    ],
                    scope=scope,
                    restarts=restarts,
                    looping=looping,
                )
            )
    return sorted(findings, key=lambda f: -f["evidence"]["restarts"])


# --- 2. container logs without rotation -------------------------------------


def scan_container_logs(
    *,
    containers_root: Path = Path("/var/lib/docker/containers"),
    daemon_json: Path = Path("/etc/docker/daemon.json"),
    min_bytes: int = 100 * MIB,
) -> list[dict]:
    """json-file logs grow forever unless the daemon sets ``log-opts.max-size``."""
    try:
        config = json.loads(daemon_json.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        config = {}
    driver = config.get("log-driver", "json-file")
    rotated = driver != "json-file" or bool(
        (config.get("log-opts") or {}).get("max-size")
    )
    logs, unreadable = [], False
    try:
        for entry in containers_root.iterdir():
            for log in entry.glob("*-json.log"):
                size = log.stat().st_size
                if size >= min_bytes:
                    logs.append((size, log))
    except PermissionError:
        unreadable = True
    except OSError:
        return []
    findings = []
    if not rotated and (logs or unreadable):
        findings.append(
            _finding(
                "container-logs",
                "medium",
                daemon_json,
                "Docker nie rotuje logów kontenerów (brak log-opts.max-size).",
                [
                    ROTATION_HINT,
                    f"dockerd --validate --config-file {daemon_json}",
                ],
                rotation_configured=False,
                unreadable=unreadable,
            )
        )
    for size, log in sorted(logs, reverse=True):
        findings.append(
            _finding(
                "container-logs",
                "low",
                log,
                f"Log kontenera {log.parent.name[:12]}: {size / MIB:.0f} MiB.",
                [f"truncate -s 0 {log}"],
                size_bytes=size,
            )
        )
    return findings


# --- 3. large stale directories in tool state stores ------------------------


def _is_stale(
    path: Path, cutoff: float, *, deadline: float | None = None
) -> bool | None:
    """True when nothing below *path* changed after *cutoff*; stops at first hit.

    Returns ``None`` when the scan deadline is reached before the tree can be
    classified; callers must not treat unknown evidence as a stale directory.
    """
    checks = 0
    try:
        for parent, _dirs, files in os.walk(path, followlinks=False):
            for name in files:
                checks += 1
                if (
                    deadline is not None
                    and checks % DEADLINE_CHECK_EVERY == 0
                    and time.monotonic() > deadline
                ):
                    return None
                if os.lstat(os.path.join(parent, name)).st_mtime > cutoff:
                    return False
    except OSError:
        return False
    return True


def _du(root: Path, depth: int, run: Runner, timeout: float | None = None) -> dict[Path, int]:
    command = ["du", "-x", "-B1", f"--max-depth={depth}", str(root)]
    if timeout is not None and run is _run:
        output = _run(command, timeout=max(1.0, timeout))
    else:
        output = run(command)
    sizes = {}
    for line in output.splitlines():
        size, _, name = line.partition("\t")
        if size.isdigit() and name:
            sizes[Path(name)] = int(size)
    return sizes


def _visit_state(
    directory: Path,
    depth: int,
    *,
    sizes: dict[Path, int],
    home: Path,
    cutoff: float,
    min_bytes: int,
    min_age_days: int,
    max_depth: int,
    findings: list[dict],
    deadline: float | None = None,
    state: dict | None = None,
) -> None:
    """Report the top-most wholly stale directory; descend only into live ones."""
    if deadline is not None and time.monotonic() > deadline:
        if state is not None:
            state["deadline_hit"] = True
        return
    try:
        children = [c for c in directory.iterdir() if c.is_dir() and not c.is_symlink()]
    except OSError:
        return
    for child in sorted(children):
        size = sizes.get(child, 0)
        if size < min_bytes or child.is_mount():
            continue
        if is_protected_path(child, home=home):
            continue
        stale = _is_stale(child, cutoff, deadline=deadline)
        if stale is None:
            if state is not None:
                state["deadline_hit"] = True
            return
        if stale:
            findings.append(
                _finding(
                    "stale-state",
                    "review",
                    child,
                    f"{size / GIB:.1f} GiB bez zmian od ponad {min_age_days} dni.",
                    [f"du -sh {child}", f"rm -rf {child}"],
                    size_bytes=size,
                )
            )
        elif depth < max_depth:
            _visit_state(
                child,
                depth + 1,
                sizes=sizes,
                home=home,
                cutoff=cutoff,
                min_bytes=min_bytes,
                min_age_days=min_age_days,
                max_depth=max_depth,
                findings=findings,
                deadline=deadline,
                state=state,
            )


def scan_stale_state(
    home: Path,
    *,
    run: Runner = _run,
    min_bytes: int = GIB,
    min_age_days: int = 14,
    max_depth: int = 4,
    now: float | None = None,
    deadline: float | None = None,
    skipped: list[str] | None = None,
) -> list[dict]:
    """Largest untouched directories below ``~/.local/state`` and ``~/.local/share``.

    Reports the top-most directory that is wholly older than the threshold, so
    one abandoned run or backup is one candidate. Always a review decision:
    state stores hold evidence as well as waste. Roots that cannot be measured
    before *deadline* (CLOCK_MONOTONIC) are named in *skipped*, never guessed.
    """
    cutoff = (now or time.time()) - min_age_days * 86400
    findings = []
    for relative in STATE_ROOTS:
        root = home / relative
        if root.is_symlink() or not root.is_dir():
            continue
        if deadline is not None and time.monotonic() > deadline:
            if skipped is not None:
                skipped.append(str(root))
            continue
        state: dict[str, bool] = {"deadline_hit": False}
        remaining = None
        if deadline is not None:
            remaining = max(1.0, deadline - time.monotonic())
        _visit_state(
            root,
            1,
            sizes=_du(root, max_depth, run, timeout=remaining),
            home=home,
            cutoff=cutoff,
            min_bytes=min_bytes,
            min_age_days=min_age_days,
            max_depth=max_depth,
            findings=findings,
            deadline=deadline,
            state=state,
        )
        if state["deadline_hit"] and skipped is not None:
            skipped.append(str(root))
    return sorted(findings, key=lambda f: -f["evidence"]["size_bytes"])


# --- 4. regenerable IDE indexes ---------------------------------------------


def _running_commands(proc: Path) -> list[str]:
    commands = []
    try:
        entries = [e for e in proc.iterdir() if e.name.isdigit()]
    except OSError:
        return commands
    for entry in entries:
        try:
            raw = (entry / "cmdline").read_bytes()
        except OSError:
            continue
        commands.append(raw.replace(b"\0", b" ").decode("utf-8", "replace"))
    return commands


def scan_ide_indexes(
    home: Path,
    *,
    run: Runner = _run,
    proc: Path = Path("/proc"),
    min_bytes: int = GIB,
    deadline: float | None = None,
) -> list[dict]:
    """JetBrains ``index`` directories are rebuilt on start; protect a running IDE."""
    root = home / ".cache" / "JetBrains"
    if root.is_symlink() or not root.is_dir():
        return []
    running = _running_commands(proc)
    findings = []
    for product in sorted(p for p in root.iterdir() if p.is_dir()):
        if deadline is not None and time.monotonic() > deadline:
            break
        index = product / "index"
        if index.is_symlink() or not index.is_dir():
            continue
        remaining = None
        if deadline is not None:
            remaining = max(1.0, deadline - time.monotonic())
        size = _du(index, 0, run, timeout=remaining).get(index, 0)
        if size < min_bytes:
            continue
        in_use = any(product.name in command for command in running)
        findings.append(
            _finding(
                "ide-index",
                "protected" if in_use else "safe",
                index,
                f"Indeks {product.name}: {size / GIB:.1f} GiB"
                + (" (IDE działa, pominięto)." if in_use else ", odtwarzalny."),
                [] if in_use else [f"rm -rf {index}"],
                size_bytes=size,
                ide_running=in_use,
            )
        )
    return findings


# --- 5. leaked and unreaped processes ---------------------------------------


def _read_meminfo_kib(proc: Path) -> dict[str, int]:
    """Read MemTotal, MemAvailable, SwapTotal and SwapFree in KiB."""
    values: dict[str, int] = {}
    try:
        text = (proc / "meminfo").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return values
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        if key not in {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}:
            continue
        parts = rest.split()
        if len(parts) >= 1 and parts[0].isdecimal():
            values[key] = int(parts[0])
    return values


def _has_zram_swap(proc: Path) -> bool | None:
    """Return True if /proc/swaps lists /dev/zram*, False if absent, None on error."""
    try:
        lines = (proc / "swaps").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in lines[1:]:
        if line.startswith("/dev/zram"):
            return True
    return False


def _read_cgroup_int(path: Path) -> int | None:
    try:
        raw = path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    if raw == "max" or not raw.isdecimal():
        return None
    return int(raw)


def _read_cgroup_events(path: Path) -> dict[str, int]:
    events: dict[str, int] = {}
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return events
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].isdecimal():
            events[parts[0]] = int(parts[1])
    return events


def _fmt_mib(num_bytes: int) -> str:
    return f"{max(1, round(num_bytes / MIB))}M"


def _cgroup_suggestions(rel_path: str, cgroup_dir: Path, high_limit: int | None, max_limit: int | None) -> list[str]:
    name = cgroup_dir.name
    if "user@" in rel_path and name.endswith((".service", ".slice")):
        cmds = [f"systemctl --user cat {name}"]
        props = []
        if high_limit is not None:
            props.append(f"MemoryHigh={_fmt_mib(high_limit * 2)}")
        if max_limit is not None:
            props.append(f"MemoryMax={_fmt_mib(max_limit * 2)}")
        if props:
            cmds.append(f"systemctl --user set-property {name} {' '.join(props)}")
        return cmds
    if name.startswith("docker-") and name.endswith(".scope"):
        short_id = name[len("docker-") : -len(".scope")][:12]
        cmds = [f"docker inspect {short_id}"]
        if max_limit is not None:
            cmds.append(f"docker update --memory {_fmt_mib(max_limit * 2)} {short_id}")
        return cmds
    return [f"cat {cgroup_dir / 'memory.events'}"]


def scan_cgroup_memory_throttling(
    *,
    cgroup_root: Path = Path("/sys/fs/cgroup"),
    proc: Path = Path("/proc"),
    min_high_events: int = 10_000,
    min_max_events: int = 10_000,
    min_swap_bytes: int = 256 * MIB,
    min_host_avail_pct: float = 20.0,
    max_cgroups: int = 4096,
) -> list[dict]:
    """Detect cgroup v2 throttling and full disk-only swap while host RAM is free."""
    mem = _read_meminfo_kib(proc)
    mem_total = mem.get("MemTotal", 0)
    mem_avail = mem.get("MemAvailable", 0)
    if mem_total <= 0:
        return []
    host_avail_pct = round(100.0 * mem_avail / mem_total, 2)
    if host_avail_pct < min_host_avail_pct:
        return []

    findings: list[dict] = []
    swap_total = mem.get("SwapTotal", 0)
    swap_free = mem.get("SwapFree", swap_total)
    if swap_total > 0:
        swap_used_pct = round(100.0 * (swap_total - swap_free) / swap_total, 2)
        zram_present = _has_zram_swap(proc)
        if swap_used_pct >= 80.0 and zram_present is False:
            findings.append(
                _finding(
                    "swap-without-zram",
                    "medium",
                    str(proc / "swaps"),
                    f"Swap zajęty w {swap_used_pct:.1f}% bez zRAM przy "
                    f"{host_avail_pct:.1f}% wolnego RAM na hoście.",
                    ["fixswap setup --profile ai", "swapon --show"],
                    swap_used_pct=swap_used_pct,
                    host_available_pct=host_avail_pct,
                    zram_present=False,
                )
            )

    if cgroup_root.is_symlink() or not cgroup_root.is_dir():
        return findings

    candidates: list[tuple[tuple[int, int], dict]] = []
    visited = 0
    try:
        walker = os.walk(cgroup_root, followlinks=False)
        for root_str, _dirs, files in walker:
            visited += 1
            if visited > max_cgroups:
                break
            if "memory.events" not in files:
                continue
            cg_dir = Path(root_str)
            if cg_dir == cgroup_root or cg_dir.is_symlink():
                continue
            high_limit = _read_cgroup_int(cg_dir / "memory.high")
            max_limit = _read_cgroup_int(cg_dir / "memory.max")
            if high_limit is None and max_limit is None:
                continue
            events = _read_cgroup_events(cg_dir / "memory.events")
            high_ev = events.get("high", 0)
            max_ev = events.get("max", 0)
            oom_ev = events.get("oom", 0)
            oom_kill_ev = events.get("oom_kill", 0)
            if high_ev < min_high_events and max_ev < min_max_events:
                continue
            swap_cur = _read_cgroup_int(cg_dir / "memory.swap.current") or 0
            mem_cur = _read_cgroup_int(cg_dir / "memory.current") or 0
            if (
                swap_cur < min_swap_bytes
                and high_ev < min_high_events * 10
                and max_ev < min_max_events * 10
            ):
                continue
            try:
                rel_path = str(cg_dir.relative_to(cgroup_root))
            except ValueError:
                rel_path = str(cg_dir)
            severity = (
                "high"
                if high_ev >= 100_000 or max_ev >= 100_000 or oom_ev > 0
                else "medium"
            )
            detail = (
                f"cgroup {cg_dir.name} throttlowany (high={high_ev}, max={max_ev}, "
                f"swap={swap_cur / MIB:.0f} MiB) przy {host_avail_pct:.1f}% wolnego RAM."
            )
            finding = _finding(
                "cgroup-memory-throttle",
                severity,
                rel_path,
                detail,
                _cgroup_suggestions(rel_path, cg_dir, high_limit, max_limit),
                high_events=high_ev,
                max_events=max_ev,
                oom_events=oom_ev,
                oom_kill_events=oom_kill_ev,
                memory_current_bytes=mem_cur,
                memory_high_bytes=high_limit,
                memory_max_bytes=max_limit,
                swap_current_bytes=swap_cur,
                host_available_pct=host_avail_pct,
            )
            candidates.append(((high_ev + max_ev, swap_cur), finding))
    except OSError:
        return findings

    candidates.sort(key=lambda item: item[0], reverse=True)
    findings.extend(item[1] for item in candidates[:10])
    return findings


def scan_processes(
    *,
    proc: Path = Path("/proc"),
    cgroup_root: Path | None = None,
    min_group: int = 50,
    min_zombies: int = 10,
    min_age_seconds: int = 86400,
    uptime: float | None = None,
    ticks: int | None = None,
) -> list[dict]:
    """Zombies per parent and big groups of identical long-idle processes.

    A group is keyed by the complete command line: leaked helpers repeat one
    exact invocation, while daemons that merely share a name (one proxy per
    port, one shim per container) differ and are not reported.
    """
    try:
        ticks = ticks or os.sysconf("SC_CLK_TCK")
        if uptime is None:
            uptime = float((proc / "uptime").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return []
    zombies: Counter[int] = Counter()
    idle: Counter[tuple[str, str, int]] = Counter()
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text()
        except OSError:
            continue
        comm = stat[stat.find("(") + 1 : stat.rfind(")")]
        fields = stat[stat.rfind(")") + 2 :].split()
        if len(fields) < 20:
            continue
        state, parent = fields[0], int(fields[1])
        age = uptime - int(fields[19]) / ticks
        if state == "Z":
            zombies[parent] += 1
        elif state == "S" and age >= min_age_seconds:
            try:
                cmdline = (entry / "cmdline").read_bytes()
            except OSError:
                continue
            if cmdline:
                text = cmdline.replace(b"\0", b" ").decode("utf-8", "replace")
                idle[(comm, text.strip(), parent)] += 1
    findings = []
    for parent, count in zombies.most_common():
        if count < min_zombies:
            break
        findings.append(
            _finding(
                "zombie-processes",
                "medium",
                f"pid {parent}",
                f"{count} procesów zombie: rodzic nie odbiera potomków "
                "(w kontenerze uruchom z init: true).",
                [f"ps -o pid,etimes,args -p {parent}"],
                parent_pid=parent,
                count=count,
            )
        )
    for (comm, cmdline, parent), count in idle.most_common():
        if count < min_group:
            break
        findings.append(
            _finding(
                "idle-process-group",
                "medium",
                comm,
                f"{count} uśpionych procesów o identycznym poleceniu, starszych "
                f"niż {min_age_seconds // 3600} h, pod rodzicem {parent}: "
                f"{cmdline[:120]}",
                [f"pgrep -a -x {comm} --older {min_age_seconds}"],
                parent_pid=parent,
                count=count,
            )
        )
    effective_cgroup = (
        cgroup_root
        if cgroup_root is not None
        else (Path("/sys/fs/cgroup") if proc == Path("/proc") else None)
    )
    if effective_cgroup is not None:
        findings.extend(
            scan_cgroup_memory_throttling(cgroup_root=effective_cgroup, proc=proc)
        )
    return findings


# --- aggregate and removal --------------------------------------------------


def scan_all(
    home: Path | None = None,
    *,
    run: Runner = _run,
    min_bytes: int = GIB,
    min_age_days: int = 14,
    budget_seconds: float = SCAN_BUDGET_SECONDS,
    progress: Callable[[str], None] | None = None,
) -> dict:
    """Run cheap detectors first, then spend the remaining budget on disk state.

    A busy host must still produce the restart-loop, container-log and process
    findings. The expensive directory measurements are bounded by
    *budget_seconds*; anything not measured is named in ``scan.skipped`` and
    ``scan.complete`` is false instead of pretending the host is clean.
    """
    started = time.monotonic()
    deadline = started + max(1.0, budget_seconds)
    skipped: list[str] = []
    home = home or Path.home()

    def notify(phase: str) -> None:
        if progress is not None:
            progress(phase)

    notify("services")
    findings = scan_restart_loops(run=run)
    notify("containers")
    findings += scan_container_logs()
    notify("processes")
    findings += scan_processes()
    notify("state")
    findings += scan_stale_state(
        home,
        run=run,
        min_bytes=min_bytes,
        min_age_days=min_age_days,
        deadline=deadline,
        skipped=skipped,
    )
    notify("ide")
    findings += scan_ide_indexes(
        home, run=run, min_bytes=min_bytes, deadline=deadline
    )

    elapsed = time.monotonic() - started
    return {
        "schema": SCHEMA,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "findings": findings,
        "reclaimable_bytes": sum(
            f["evidence"].get("size_bytes", 0) for f in findings if f["removable"]
        ),
        "scan": {
            "budget_seconds": budget_seconds,
            "elapsed_seconds": round(elapsed, 3),
            "complete": not skipped and elapsed <= max(1.0, budget_seconds),
            "skipped": skipped,
        },
    }


def _remove_tree(path: Path) -> int | None:
    """Remove *path*; return the errno of the first entry that could not go.

    Trees copied from read-only stores keep directories without the owner
    write bit, so an entry owned by this user is made writable and retried
    once. Entries owned by somebody else stay, and the caller reports what is
    left instead of claiming either success or an untouched directory.
    """
    first_error: list[int] = []

    def retry(function, target, error) -> None:
        if isinstance(error, tuple):  # Python < 3.12 passes sys.exc_info()
            error = error[1]
        try:
            for entry in (os.path.dirname(target), target):
                st = os.lstat(entry)
                if st.st_uid != os.getuid() or stat.S_ISLNK(st.st_mode):
                    continue
                if stat.S_ISDIR(st.st_mode):
                    os.chmod(entry, st.st_mode | stat.S_IRWXU)
                elif stat.S_ISREG(st.st_mode):
                    os.chmod(entry, st.st_mode | stat.S_IWUSR)
            function(target)
        except OSError as again:
            if not first_error:
                first_error.append(again.errno or getattr(error, "errno", 0) or 0)

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=retry)
    else:
        shutil.rmtree(path, onerror=retry)
    return first_error[0] if first_error else None


def remove_paths(
    paths: Sequence[Path],
    findings: Sequence[dict],
    *,
    home: Path | None = None,
    receipt_dir: Path | None = None,
) -> dict:
    """Delete only paths a current scan marks removable; write one receipt.

    A tree that could only be removed in part is listed under ``partial`` with
    the bytes that remain, never under ``removed`` or ``refused``.
    """
    home = home or Path.home()
    allowed = {f["subject"]: f for f in findings if f["removable"]}
    removed, refused, partial = [], [], []
    for path in paths:
        finding = allowed.get(str(path))
        reason = None
        if finding is None:
            reason = "not_a_current_removable_finding"
        elif path.is_symlink() or not path.is_dir():
            reason = "not_a_plain_directory"
        elif home.resolve() not in path.resolve().parents:
            reason = "outside_home"
        elif is_protected_path(path, home=home):
            reason = "protected_path"
        if reason:
            refused.append({"path": str(path), "reason": reason})
            continue
        size = finding["evidence"].get("size_bytes", 0)
        try:
            errno_left = _remove_tree(path)
        except OSError as error:
            errno_left = error.errno or 0
        if not path.exists():
            removed.append(
                {"path": str(path), "category": finding["category"], "size_bytes": size}
            )
            continue
        remaining = measure_tree(path)
        partial.append(
            {
                "path": str(path),
                "category": finding["category"],
                "reason": f"os_error:{errno_left}",
                "remaining_bytes": remaining,
                "freed_bytes": max(size - remaining, 0),
            }
        )
    receipt = {
        "schema": RECEIPT_SCHEMA,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "removed": removed,
        "partial": partial,
        "refused": refused,
        "freed_bytes": sum(item["size_bytes"] for item in removed)
        + sum(item["freed_bytes"] for item in partial),
    }
    if receipt_dir is not None and (removed or partial):
        receipt_dir.mkdir(parents=True, exist_ok=True)
        name = f"host-anomaly-removal-{int(time.time())}.json"
        (receipt_dir / name).write_text(
            json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        receipt["receipt_path"] = str(receipt_dir / name)
    return receipt
