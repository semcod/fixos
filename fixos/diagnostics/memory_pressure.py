"""Explain RAM and swap use, one read-only URI operation per function.

A process list alone hides memory: files on a tmpfs such as ``/tmp`` live in RAM
or swap but belong to no process. These steps never stop a process.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import psutil

from fixos.diagnostics.memory_candidates import (
    IdleMemoryCandidateCleaner,
    capture_memory_snapshot,
    read_process_vmswap_bytes,
)

RAM_WARNING, RAM_CRITICAL = 80.0, 90.0
SWAP_WARNING, SWAP_CRITICAL = 70.0, 90.0
# Files in memory above this share of RAM are worth a look on their own.
FILES_IN_MEMORY_SHARE = 0.1
Prior = Mapping[str, dict]


def _files_in_memory() -> list[dict[str, Any]]:
    rows, seen = [], set()
    try:
        partitions = psutil.disk_partitions(all=True)
    except (psutil.Error, OSError):
        return []
    for item in partitions:
        if item.fstype not in ("tmpfs", "ramfs") or item.mountpoint in seen:
            continue
        seen.add(item.mountpoint)
        try:
            used = psutil.disk_usage(item.mountpoint).used
        except OSError:
            continue
        if used >= 64 * 1024**2:
            rows.append({"path": item.mountpoint, "bytes": used})
    return sorted(rows, key=lambda row: -row["bytes"])


def observe(params: dict[str, Any], prior: Prior) -> dict[str, Any]:
    """Measure RAM, swap, memory pressure and files kept in memory."""
    from fixos.diagnostics.quick_snapshot import _read_pressure_avg10

    memory = capture_memory_snapshot()
    stalled = _read_pressure_avg10("memory", "full")
    ram, swap = memory["ram_percent"], memory["swap_percent"]
    if ram >= RAM_CRITICAL or (stalled or 0) >= 10:
        level = "critical"
    elif ram >= RAM_WARNING or swap >= SWAP_WARNING or (stalled or 0) >= 1:
        # Full swap with free RAM is slow history, not a present shortage.
        level = "warning"
    else:
        level = "ok"
    files = _files_in_memory()
    return {
        **memory,
        "stalled_percent": stalled,
        "files_in_memory": files,
        "files_in_memory_bytes": sum(row["bytes"] for row in files),
        "level": level,
    }


def consumers(params: dict[str, Any], prior: Prior) -> dict[str, Any]:
    """Group processes by program and rank them by RAM plus swap."""
    groups: dict[str, dict[str, Any]] = {}
    for process in psutil.process_iter(["name", "memory_info"]):
        info = process.info.get("memory_info")
        if info is None:
            continue
        name = process.info.get("name") or "?"
        group = groups.setdefault(name, {"name": name, "processes": 0, "ram_bytes": 0, "swap_bytes": 0})
        group["processes"] += 1
        group["ram_bytes"] += info.rss
        group["swap_bytes"] += read_process_vmswap_bytes(process.pid)
    ranked = sorted(groups.values(), key=lambda g: (-(g["ram_bytes"] + g["swap_bytes"]), g["name"]))
    limit = int(params.get("limit", 10))
    # Shared pages are counted in every process, so a group is an upper bound.
    return {"programs": ranked[:limit], "count": len(ranked), "shared_memory_counted_twice": True}


def advise(params: dict[str, Any], prior: Prior) -> dict[str, Any]:
    """Name the next step for each cause. Commands only show or ask, never act."""
    observed = prior.get("fixos://memory/observe") or observe({}, {})
    advice = []
    total = observed["ram_total_bytes"]
    if total and observed["files_in_memory_bytes"] >= FILES_IN_MEMORY_SHARE * total:
        advice.append(
            {
                "cause": "files-in-memory",
                "bytes": observed["files_in_memory_bytes"],
                "command": f"fixos flow run storage --set path={observed['files_in_memory'][0]['path']}",
            }
        )
    idle = IdleMemoryCandidateCleaner().scan_memory()["candidates"]
    if idle:
        advice.append(
            {
                "cause": "idle-applications",
                "names": sorted({item["name"] for item in idle}),
                "bytes": sum(item["total_memory_bytes"] for item in idle),
                "command": "fixos auto",
            }
        )
    return {"level": observed["level"], "advice": advice, "count": len(advice)}
