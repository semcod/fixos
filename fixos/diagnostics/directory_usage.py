"""Bounded, read-only map of the directories that fill a filesystem.

A list of large files misses millions of small ones. This module runs ``du`` for
many small parts of a tree at low priority. When the time ends, the finished
parts stay valid and every unfinished part is named.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SCHEMA = "fixos.directory-usage/v1"
_PART_DEPTH = 2  # Every ``du`` call measures one directory at this depth.
_DOMINANT_CHILD = 0.8


def _entries(path: Path, device: int) -> tuple[list[Path], int, bool]:
    """Return ``(directories, bytes of direct files, readable)`` on one device."""
    directories: list[Path] = []
    size = 0
    try:
        with os.scandir(path) as listing:
            for entry in listing:
                info = entry.stat(follow_symlinks=False)
                if entry.is_dir(follow_symlinks=False):
                    if info.st_dev == device:
                        directories.append(Path(entry.path))
                else:
                    size += info.st_blocks * 512
    except OSError:
        return directories, size, False
    return directories, size, True


def _du(path: Path, depth: int, deadline: float) -> tuple[dict[Path, int], str]:
    """Measure one directory; a stopped run keeps the lines that it printed."""
    left = deadline - time.monotonic()
    if left <= 0:
        return {path: 0}, "not-measured"
    prefix = ["nice", "-n", "15"] if shutil.which("nice") else []
    if shutil.which("ionice"):
        prefix += ["ionice", "-c", "3"]
    process = subprocess.Popen(
        [*prefix, "du", "-x", "-k", "-d", str(depth), "--", str(path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    status = "complete"
    try:
        output, _ = process.communicate(timeout=left)
    except subprocess.TimeoutExpired:
        process.kill()
        output, _ = process.communicate()
        status = "timed-out"
    else:
        if process.returncode:
            status = "unreadable-parts"
    sizes: dict[Path, int] = {}
    for line in output.split(b"\n")[:-1]:
        number, _, name = line.partition(b"\t")
        if number.isdigit():
            sizes[Path(os.fsdecode(name))] = int(number) * 1024
    if path not in sizes:
        # Count only the finished directories that no other finished one contains.
        sizes[path] = sum(
            size for item, size in sizes.items() if not any(p in sizes for p in item.parents)
        )
    return sizes, status


def _parents(path: Path, root: Path) -> Iterator[Path]:
    while path != root:
        path = path.parent
        yield path


def measure_directories(
    root: Path,
    *,
    depth: int = 4,
    min_bytes: int = 10**9,
    max_seconds: float = 120.0,
    workers: int = 4,
) -> dict:
    """Return directories of at least ``min_bytes``, largest first."""
    if not hasattr(os.stat_result, "st_blocks") or not shutil.which("du"):
        raise OSError("Mapa katalogów wymaga programu du.")
    root = Path(os.path.abspath(root))
    deadline = time.monotonic() + max_seconds
    device = root.stat().st_dev
    sizes: dict[Path, int] = {root: 0}
    incomplete: dict[Path, str] = {}

    def add(path: Path, size: int) -> None:
        sizes[path] = sizes.get(path, 0) + size
        for parent in _parents(path, root):
            sizes[parent] = sizes.get(parent, 0) + size

    parts = [root]
    for _ in range(_PART_DEPTH):
        level, parts = parts, []
        for directory in level:
            children, size, readable = _entries(directory, device)
            add(directory, size)
            parts += children
            if not readable:
                incomplete[directory] = "unreadable-parts"

    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = [(p, pool.submit(_du, p, max(depth - _PART_DEPTH, 0), deadline)) for p in parts]
        for part, job in jobs:
            measured, status = job.result()
            add(part, measured.pop(part))
            sizes.update(measured)
            if status != "complete":
                incomplete[part] = status

    lower_bounds = set(incomplete)
    for path in incomplete:
        lower_bounds.update(_parents(path, root))
    large = {p: s for p, s in sizes.items() if s >= min_bytes and p != root}
    dominated = {
        p.parent for p, s in large.items() if s >= _DOMINANT_CHILD * sizes.get(p.parent, 0)
    }
    usage = shutil.disk_usage(root)
    return {
        "schema": SCHEMA,
        "root": str(root),
        "status": "partial" if incomplete else "complete",
        "measured_bytes": sizes[root],
        "filesystem_used_bytes": usage.used,
        "filesystem_free_bytes": usage.free,
        "directories": [
            {"path": str(p), "allocated_bytes": s, "at_least": p in lower_bounds}
            for p, s in sorted(large.items(), key=lambda item: (-item[1], str(item[0])))
            if p not in dominated
        ],
        "incomplete": [
            {"path": str(p), "status": s} for p, s in sorted(incomplete.items())
        ],
    }
