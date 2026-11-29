"""Read-only Linux process-state summary for ``fixos anomalies --processes-only``.

Counts tasks per scheduler state and reports uninterruptible waits (``D``)
separately from zombies (``Z``). Only ``/proc/<pid>/stat`` (and, when readable,
``/proc/<pid>/wchan``) are read: no disk scan, no mutation, no command line.
On a host without a usable ``/proc`` the summary is empty and ``available`` is
false, never an invented zero.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

SCHEMA = "fixos.process-states/v1"
MAX_GROUPS = 10
MAX_SAMPLE_PIDS = 5
_UNKNOWN_WCHAN = "unknown"


def _read_wchan(entry: Path) -> str:
    try:
        value = (entry / "wchan").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return _UNKNOWN_WCHAN
    return value if value and value != "0" else _UNKNOWN_WCHAN


def _parse_stat(text: str) -> tuple[str, str] | None:
    """Return ``(comm, state)``; ``comm`` may contain spaces and parentheses."""
    start, end = text.find("("), text.rfind(")")
    if start < 0 or end < start:
        return None
    fields = text[end + 2 :].split()
    if not fields:
        return None
    return text[start + 1 : end], fields[0]


def summarize_process_states(proc: Path = Path("/proc")) -> dict:
    """Summarize task states under *proc* without touching anything else."""
    by_state: Counter[str] = Counter()
    wait_groups: dict[tuple[str, str], list[int]] = {}
    by_wchan: Counter[str] = Counter()
    unreadable = 0
    try:
        entries = [e for e in proc.iterdir() if e.name.isdigit()]
    except OSError:
        entries = []
    for entry in entries:
        try:
            parsed = _parse_stat((entry / "stat").read_text(encoding="utf-8", errors="replace"))
        except OSError:
            unreadable += 1
            continue
        if parsed is None:
            unreadable += 1
            continue
        comm, state = parsed
        by_state[state] += 1
        if state == "D":
            wchan = _read_wchan(entry)
            by_wchan[wchan] += 1
            wait_groups.setdefault((comm, wchan), []).append(int(entry.name))
    groups = sorted(wait_groups.items(), key=lambda item: (-len(item[1]), item[0]))
    return {
        "schema": SCHEMA,
        "available": bool(entries),
        "total_tasks": sum(by_state.values()),
        "unreadable_tasks": unreadable,
        "by_state": dict(sorted(by_state.items())),
        "uninterruptible_d_count": by_state.get("D", 0),
        "zombie_count": by_state.get("Z", 0),
        "uninterruptible_by_wchan": dict(by_wchan.most_common(MAX_GROUPS)),
        "uninterruptible_groups": [
            {
                "comm": comm,
                "wchan": wchan,
                "count": len(pids),
                "sample_pids": sorted(pids)[:MAX_SAMPLE_PIDS],
            }
            for (comm, wchan), pids in groups[:MAX_GROUPS]
        ],
    }
