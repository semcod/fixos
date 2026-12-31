"""Explain a full filesystem and plan a safe cleanup, one URI operation per function.

A filesystem can run out of bytes or of files (inodes); both end with "no space
left on device". The steps follow the way a careful operator works:

observe    which limit is close, and how fast the use grows
consumers  which directories hold the files, when they changed, who uses them
classify   what is a finished test leftover and what only a person can judge
plan       the exact directories to remove, bound to their identity by a hash
apply      check every directory again and remove only unchanged, unused ones
verify     measure again

Age or size alone never makes a directory removable.
"""

from __future__ import annotations

import os
import re
import tempfile
import time
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import psutil

from fixos.poa_registry import canonical_json_digest

FILES_WARNING, FILES_CRITICAL = 75.0, 95.0
BYTES_WARNING, BYTES_CRITICAL = 85.0, 95.0
_MEMORY_FILESYSTEMS = frozenset({"tmpfs", "ramfs"})
_LEFTOVER = re.compile(
    r"pytest-of-[^/]+(?:/(?:pytest-\d+|garbage-[0-9a-f-]{36}))?|(?:heyasa-pytest-|pip-build-env-)[^/]+"
)
_MAP_DEPTH = 4
_DOMINANT_CHILD = 0.8
_LEVELS = {"ok": 0, "warning": 1, "critical": 2}
Prior = Mapping[str, dict]


# ── observe ──────────────────────────────────────────────────────────────


def _filesystem_type(path: str) -> str:
    best, kind = "", "unknown"
    try:
        partitions = psutil.disk_partitions(all=True)
    except (psutil.Error, OSError):
        return kind
    for item in partitions:
        mount = item.mountpoint.rstrip(os.sep) or os.sep
        inside = path == mount or path.startswith(mount.rstrip(os.sep) + os.sep)
        if inside and len(mount) >= len(best):
            best, kind = mount, item.fstype
    return kind


def _level(percent: float, warning: float, critical: float) -> str:
    return "critical" if percent >= critical else "warning" if percent >= warning else "ok"


def _measure_filesystem(path: str) -> dict[str, Any]:
    usage = psutil.disk_usage(path)
    row: dict[str, Any] = {
        "path": path,
        "type": _filesystem_type(path),
        "bytes": {
            "total": usage.total,
            "used": usage.used,
            "free": usage.free,
            "percent": float(usage.percent),
        },
        "files": None,
    }
    row["in_memory"] = row["type"] in _MEMORY_FILESYSTEMS
    if hasattr(os, "statvfs"):
        stat = os.statvfs(path)
        if stat.f_files > 0:  # btrfs and some network filesystems have no limit.
            used = stat.f_files - stat.f_ffree
            row["files"] = {
                "total": stat.f_files,
                "used": used,
                "free": stat.f_favail,
                "percent": round(100.0 * used / stat.f_files, 1),
            }
    levels = {"bytes": _level(row["bytes"]["percent"], BYTES_WARNING, BYTES_CRITICAL)}
    if row["files"]:
        levels["files"] = _level(row["files"]["percent"], FILES_WARNING, FILES_CRITICAL)
    row["limiting"] = max(levels, key=lambda name: (_LEVELS[levels[name]], row[name]["percent"]))
    row["level"] = levels[row["limiting"]]
    return row


def _default_paths() -> list[str]:
    paths = [os.path.abspath(os.sep), str(Path.home()), tempfile.gettempdir(), "/tmp", "/dev/shm"]
    chosen, devices = [], set()
    for path in paths:
        try:
            device = os.stat(path).st_dev
        except OSError:
            continue
        if device not in devices:
            devices.add(device)
            chosen.append(path)
    return chosen


def observe(params: dict[str, Any], prior: Prior) -> dict[str, Any]:
    """Measure bytes and files of the main filesystems, and their growth."""
    paths = [os.path.abspath(params["path"])] if params.get("path") else _default_paths()
    seconds = float(params.get("sample_seconds", 2))
    rows = []
    for path in paths:
        try:
            rows.append(_measure_filesystem(path))
        except OSError:
            if params.get("path"):
                raise
    if seconds > 0 and rows:
        started = time.monotonic()
        time.sleep(seconds)
        for row in rows:
            later = _measure_filesystem(row["path"])
            elapsed = time.monotonic() - started
            unit = row["limiting"]
            per_minute = int((later[unit]["used"] - row[unit]["used"]) * 60 / elapsed)
            minutes = round(later[unit]["free"] / per_minute) if per_minute > 0 else None
            row["growth"] = {
                "unit": unit,
                "per_minute": per_minute,
                "sample_seconds": round(elapsed, 1),
                "minutes_to_full": minutes,
            }
    rows.sort(key=lambda row: (-_LEVELS[row["level"]], -row[row["limiting"]]["percent"]))
    return {
        "filesystems": rows,
        "pressured": sum(row["level"] != "ok" for row in rows),
    }


# ── consumers ────────────────────────────────────────────────────────────


def process_references(base: str) -> dict[str, list[dict[str, Any]]] | None:
    """Map paths below `base` to the processes that name or hold them.

    Reads working directories, open files, command lines and environments.
    Only the matching paths leave this function. None means that this system
    does not show it, so nothing may be treated as unused.
    """
    base = os.path.realpath(base)
    if not os.path.isdir("/proc/self/fd"):
        return None
    prefix = base.rstrip(os.sep) + os.sep
    pattern = re.compile(re.escape(os.fsencode(prefix)) + rb"[^\0\s'\":;,=)]+")
    found: dict[str, list[dict[str, Any]]] = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        if int(pid) == os.getpid():
            continue
        root = f"/proc/{pid}"
        paths: set[str] = set()
        links = [f"{root}/cwd"]
        try:
            links += [f"{root}/fd/{name}" for name in os.listdir(f"{root}/fd")]
        except OSError:
            pass
        for link in links:
            try:
                target = os.readlink(link)
            except OSError:
                continue
            if target.startswith(prefix):
                paths.add(target.removesuffix(" (deleted)"))
        for name in ("cmdline", "environ"):
            try:
                with open(f"{root}/{name}", "rb") as handle:
                    text = handle.read(1024 * 1024)
            except OSError:
                continue
            paths.update(os.fsdecode(match).rstrip("/") for match in pattern.findall(text))
        if not paths:
            continue
        try:
            with open(f"{root}/comm", encoding="utf-8", errors="replace") as handle:
                command = handle.read().strip()
        except OSError:
            continue
        for path in paths:
            found.setdefault(path, []).append({"pid": int(pid), "name": command})
    return found


def _users_of(path: str, references: Mapping[str, list[dict]] | None) -> list[dict[str, Any]]:
    path = os.path.realpath(path)
    users = {
        user["pid"]: user
        for name, holders in (references or {}).items()
        if name == path or name.startswith(path + os.sep)
        for user in holders
    }
    return [users[pid] for pid in sorted(users)]


def map_tree(root: str, max_seconds: float, depth: int = _MAP_DEPTH) -> dict[str, Any]:
    """Count files, allocated bytes and the newest change of directories below `root`."""
    deadline = time.monotonic() + max_seconds
    device = os.lstat(root).st_dev
    nodes: dict[str, list[float]] = {}  # path -> [files, bytes, newest change]
    linked: set[int] = set()
    incomplete: set[str] = set()
    timed_out = False
    pending: list[tuple[str, tuple[str, ...]]] = [(root, (root,))]
    while pending:
        if time.monotonic() > deadline:
            timed_out = True
            incomplete.update(name for _, owners in pending for name in owners)
            break
        current, owners = pending.pop()
        files, size, newest = 0, 0, 0.0
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        info = entry.stat(follow_symlinks=False)
                        if entry.is_dir(follow_symlinks=False):
                            # The entry itself is counted in its own directory.
                            if info.st_dev == device:
                                below = (*owners, entry.path) if len(owners) <= depth else owners
                                node = nodes.setdefault(below[-1], [0, 0, 0.0])
                                if below[-1] == entry.path:
                                    node[2] = info.st_mtime
                                for name in below:
                                    total = nodes.setdefault(name, [0, 0, 0.0])
                                    total[0] += 1
                                    total[1] += getattr(info, "st_blocks", 0) * 512
                                pending.append((entry.path, below))
                            continue
                    except OSError:
                        continue
                    if info.st_nlink > 1:
                        if info.st_ino in linked:
                            continue
                        linked.add(info.st_ino)
                    files += 1
                    size += info.st_blocks * 512 if hasattr(info, "st_blocks") else info.st_size
                    newest = max(newest, info.st_mtime)
        except OSError:
            incomplete.update(owners)
        for name in owners:
            node = nodes.setdefault(name, [0, 0, 0.0])
            node[0] += files
            node[1] += size
            node[2] = max(node[2], newest)
    return {
        "nodes": {
            name: {"files": int(files), "bytes": int(size), "newest": newest}
            for name, (files, size, newest) in nodes.items()
        },
        "incomplete": incomplete,
        "timed_out": timed_out,
    }


def _largest(nodes: Mapping[str, dict], root: str, unit: str, limit: int) -> list[str]:
    """Largest directories; a parent is dropped when one child holds most of it."""
    total = max(nodes.get(root, {}).get(unit, 0), 1)
    large = {n: v[unit] for n, v in nodes.items() if n != root and v[unit] >= 0.02 * total}
    dominated = {
        os.path.dirname(name)
        for name, value in large.items()
        if value >= _DOMINANT_CHILD * nodes.get(os.path.dirname(name), {}).get(unit, 0)
    }
    return sorted((n for n in large if n not in dominated), key=lambda n: (-large[n], n))[:limit]


def _is_temporary(row: Mapping[str, Any]) -> bool:
    return row["in_memory"] or os.path.realpath(row["path"]) in {
        os.path.realpath(tempfile.gettempdir()),
        os.path.realpath("/tmp"),
    }


def _disk_consumers(path: str, limit: int, max_seconds: float) -> tuple[list[dict], list[str]]:
    """Directories of a large disk, measured by many small low-priority `du` runs."""
    from fixos.diagnostics.directory_usage import measure_directories

    root = Path.home() if path == os.path.abspath(os.sep) else Path(path)
    report = measure_directories(root, depth=4, min_bytes=10**9, max_seconds=max_seconds)
    items = [
        {"path": d["path"], "files": None, "bytes": d["allocated_bytes"], "at_least": d["at_least"]}
        for d in report["directories"][:limit]
    ]
    # A large directory that ran out of time would otherwise just be absent.
    timed_out = {
        os.path.join(root, os.path.relpath(part["path"], root).split(os.sep)[0])
        for part in report["incomplete"]
        if part["status"] != "unreadable-parts"
    }
    return items, sorted(timed_out)


def consumers(params: dict[str, Any], prior: Prior) -> dict[str, Any]:
    """Show which directories use the limiting resource, with evidence of use."""
    observed = prior.get("fixos://storage/observe") or observe(
        {**({"path": params["path"]} if params.get("path") else {}), "sample_seconds": 0}, {}
    )
    limit = int(params.get("limit", 10))
    rows = [r for r in observed["filesystems"] if r["level"] != "ok" or _is_temporary(r)]
    if params.get("path"):
        rows = [r for r in observed["filesystems"] if r["path"] == os.path.abspath(params["path"])]
    seconds = float(params.get("max_seconds", 45)) / max(len(rows), 1)
    targets = []
    for row in rows:
        path, unit = row["path"], row["limiting"]
        if _is_temporary(row) or unit == "files":
            tree = map_tree(path, seconds)
            unfinished = [path] if tree["timed_out"] else []
            items = [
                {"path": name, **tree["nodes"][name], "at_least": name in tree["incomplete"]}
                for name in _largest(tree["nodes"], path, unit, limit)
            ]
        else:
            items, unfinished = _disk_consumers(path, limit, seconds)
        references = process_references(path)
        for item in items:
            item["used_by"] = _users_of(item["path"], references)[:5]
        targets.append(
            {
                "path": path,
                "unit": unit,
                "unfinished": unfinished,
                "processes_visible": references is not None,
                "directories": items,
            }
        )
    return {"targets": targets, "count": sum(len(t["directories"]) for t in targets)}


# ── classify ─────────────────────────────────────────────────────────────


def _removable(base: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split stale entries of a temporary directory into removable and to-be-reviewed."""
    from fixos.cli._cleanup_space import _scan_tmp

    references = process_references(base)
    if references is None or not hasattr(os, "getuid"):
        return [], []
    removable, review = [], []
    for candidate in _scan_tmp(days=1.0, tmp_dir=base):
        path = str(candidate["path"])
        try:
            info = os.lstat(path)
        except OSError:
            continue
        item = {"path": path, "device": info.st_dev, "inode": info.st_ino}
        users = _users_of(path, references)
        if users:
            review.append({**item, "reason": "in-use", "used_by": users[:5]})
        elif info.st_uid != os.getuid():
            review.append({**item, "reason": "other-owner"})
        elif not _LEFTOVER.fullmatch(os.path.relpath(path, base)) or os.path.islink(path):
            review.append({**item, "reason": "unknown-content"})
        else:
            removable.append({**item, "reason": "finished-test-run"})
    return removable, review


def _contains(parent: str, child: str) -> bool:
    return child == parent or child.startswith(parent + os.sep)


def _verdict(directory: Mapping[str, Any], removable: Iterable[Mapping[str, Any]]) -> str:
    path = directory["path"]
    if any(_contains(item["path"], path) for item in removable):
        return "removable"
    if any(_contains(path, item["path"]) for item in removable):
        return "partly-removable"
    return "in-use" if directory["used_by"] else "review"


def classify(params: dict[str, Any], prior: Prior) -> dict[str, Any]:
    """Separate finished test leftovers from data that only a person can judge."""
    found = prior.get("fixos://storage/consumers") or consumers(params, prior)
    observed = prior.get("fixos://storage/observe") or {"filesystems": []}
    in_memory = {row["path"] for row in observed["filesystems"] if row["in_memory"]}
    roots = {os.path.realpath(tempfile.gettempdir()), os.path.realpath("/tmp")}
    removable: list[dict] = []
    review: list[dict] = []
    directories = []
    for target in found["targets"]:
        mine: list[dict] = []
        if os.path.realpath(target["path"]) in roots or target["path"] in in_memory:
            mine, other = _removable(target["path"])
            for item in mine:
                tree = map_tree(item["path"], 10)
                size = tree["nodes"].get(item["path"], {"files": 0, "bytes": 0})
                item.update(files=size["files"] + 1, bytes=size["bytes"])
            removable += mine
            review += other
        directories += [
            {**directory, "verdict": _verdict(directory, mine)} for directory in target["directories"]
        ]
    return {
        "directories": directories,
        "removable": removable,
        "review": review,
        "count": len(removable),
    }


# ── plan, apply, verify ──────────────────────────────────────────────────


def _plan_hash(items: Iterable[Mapping[str, Any]]) -> str:
    return canonical_json_digest(sorted([i["path"], i["device"], i["inode"]] for i in items))


def plan(params: dict[str, Any], prior: Prior) -> dict[str, Any]:
    """List the exact removals, and the commands for what this flow does not remove."""
    classified = prior.get("fixos://storage/classify") or classify(params, prior)
    observed = prior.get("fixos://storage/observe") or observe({"sample_seconds": 0}, {})
    items = sorted(classified["removable"], key=lambda item: (-item["files"], item["path"]))
    next_steps = []
    for row in observed["filesystems"]:
        if row["level"] != "ok" and not _is_temporary(row) and row["limiting"] == "bytes":
            goal = int(row["bytes"]["total"] * (100 - BYTES_WARNING) / 100 / 1024**3)
            next_steps.append(
                {
                    "path": row["path"],
                    "commands": [f"fixos cleanup --free-gb {goal} --dry-run", "fixos run-scratch"],
                }
            )
    return {
        "items": items,
        "count": len(items),
        "files": sum(item["files"] for item in items),
        "bytes": sum(item["bytes"] for item in items),
        "plan_hash": _plan_hash(items),
        "next_steps": next_steps,
    }


def apply(params: dict[str, Any], prior: Prior) -> dict[str, Any]:
    """Remove the planned directories that are still unchanged and unused."""
    from fixos.diagnostics.run_scratch import _remove_tree

    planned = prior.get("fixos://storage/plan")
    if not planned or _plan_hash(planned["items"]) != planned["plan_hash"]:
        raise ValueError("Usuwanie wymaga planu z tego samego przebiegu.")
    fresh: dict[tuple, dict] = {}
    for base in sorted({_base_of(item["path"]) for item in planned["items"]}):
        for item in _removable(base)[0]:
            fresh[item["path"], item["device"], item["inode"]] = item
    outcomes = []
    for item in planned["items"]:
        outcome = {"path": item["path"], "files": item["files"], "status": "removed"}
        if (item["path"], item["device"], item["inode"]) not in fresh:
            outcome["status"] = "changed-or-in-use"
        else:
            try:
                _remove_tree(Path(item["path"]))
            except OSError as error:
                outcome.update(status="failed", error=str(error))
        outcomes.append(outcome)
    removed = [o for o in outcomes if o["status"] == "removed"]
    return {
        "plan_hash": planned["plan_hash"],
        "items": outcomes,
        "removed": len(removed),
        "kept": len(outcomes) - len(removed),
    }


def _base_of(path: str) -> str:
    """The temporary directory of a planned item; pytest runs are one level lower."""
    parent = os.path.dirname(path)
    return os.path.dirname(parent) if os.path.basename(parent).startswith("pytest-of-") else parent


def verify(params: dict[str, Any], prior: Prior) -> dict[str, Any]:
    """Measure again and compare with the first measurement of this run."""
    before = {r["path"]: r for r in (prior.get("fixos://storage/observe") or {}).get("filesystems", [])}
    paths = list(before) or _default_paths()
    rows = []
    for path in paths:
        after = _measure_filesystem(path)
        first = before.get(path)
        rows.append(
            {
                "path": path,
                "level": after["level"],
                "bytes_percent": after["bytes"]["percent"],
                "files_percent": after["files"]["percent"] if after["files"] else None,
                "bytes_percent_before": first["bytes"]["percent"] if first else None,
                "files_percent_before": first["files"]["percent"] if first and first["files"] else None,
            }
        )
    return {"filesystems": rows, "pressured": sum(row["level"] != "ok" for row in rows)}
