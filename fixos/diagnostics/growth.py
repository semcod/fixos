"""Find directories whose similar entries multiply. Read-only.

A size shows that a disk is full, but not that a program adds thousands of
entries a day and never removes them. The names of such entries differ only in
a counter, a date, a hash or a random end, so they are counted by the rest.
"""

from __future__ import annotations

import os
import re
import time
from collections import Counter, defaultdict, deque
from pathlib import Path

SCHEMA = "fixos.directory-growth/v1"
MIN_ENTRIES = 200
MIN_PER_DAY = 20
_MIN_DAYS = 3
_MAX_DEPTH = 4
_MAX_STAT = 20_000  # More entries of one directory are counted from a sample.
_DAY = 86400
_VARIABLE = re.compile(r"[0-9a-f]{8,}|\d+")
_PLAIN_END = re.compile(r"[0-9a-f]{8,}$|(?:^|[^A-Za-z0-9])[A-Za-z]*\d+$")
_RANDOM_END = 8
_SKIPPED = frozenset(("node_modules", ".git", "site-packages", "__pycache__", "Trash"))


def name_pattern(name: str) -> str:
    """Replace the variable parts of a name: ``job-17.json`` is ``job-#.json``."""
    stem, suffix = os.path.splitext(name)
    fixed = _VARIABLE.sub("#", stem)
    end = stem[-6:]
    plain = _PLAIN_END.search(stem)  # A hash, or a word with a counter.
    if len(stem) >= _RANDOM_END and not plain and re.fullmatch(r"[A-Za-z0-9]{6}", end):
        kinds = (any(map(str.isupper, end)), any(map(str.islower, end)), any(map(str.isdigit, end)))
        if sum(kinds) >= 2:
            fixed = _VARIABLE.sub("#", stem[:-_RANDOM_END]) + "*"
    return fixed + suffix


def _describe(directory: str, pattern: str, count: int, names: list[str], now: float) -> dict | None:
    step = max(1, len(names) // _MAX_STAT)
    ages = []
    for name in names[::step]:
        try:
            ages.append(max(0.0, now - os.lstat(os.path.join(directory, name)).st_mtime))
        except OSError:
            continue
    if not ages:
        return None
    days = Counter(int(age // _DAY) for age in ages)
    scale = count / len(ages)
    week = sum(number for day, number in days.items() if day < 7)
    per_day = week * scale / min(7.0, max(1.0, max(ages) / _DAY))
    # Entries of one or two days are a single job, such as an unpacked archive.
    if len(days) < _MIN_DAYS or per_day < MIN_PER_DAY:
        return None
    return {
        "directory": directory,
        "pattern": pattern,
        "entries": count,
        "last_day": round(days[0] * scale),
        "per_day": round(per_day),
        "oldest_days": round(max(ages) / _DAY, 1),
        "sampled": step > 1,
    }


def default_roots(home: Path) -> list[Path]:
    """Hidden directories of the user and the temporary directories."""
    hidden = [path for path in home.iterdir() if path.name.startswith(".") and path.is_dir()]
    return sorted(path for path in hidden if not path.is_symlink()) + [Path("/tmp"), Path("/var/tmp")]


def find_growth(roots: list[Path], *, max_seconds: float = 45.0, min_entries: int = MIN_ENTRIES) -> dict:
    """Groups of similar names that grew on several days, the fastest first."""
    now = time.time()
    deadline = time.monotonic() + max_seconds
    pending = deque((str(root), 0) for root in roots)
    groups = []
    unreadable = 0
    while pending and time.monotonic() < deadline:
        directory, depth = pending.popleft()
        names = defaultdict(list)
        children = defaultdict(list)
        try:
            with os.scandir(directory) as listing:
                for entry in listing:
                    pattern = name_pattern(entry.name)
                    names[pattern].append(entry.name)
                    if entry.is_dir(follow_symlinks=False) and entry.name not in _SKIPPED:
                        children[pattern].append(entry.path)
        except OSError:
            unreadable += 1
            continue
        for pattern, members in names.items():
            if len(members) >= min_entries:
                found = _describe(directory, pattern, len(members), members, now)
                if found:
                    groups.append(found)
            elif depth < _MAX_DEPTH:
                pending.extend((path, depth + 1) for path in children[pattern])
    groups.sort(key=lambda group: group["per_day"], reverse=True)
    return {
        "schema": SCHEMA,
        "roots": [str(root) for root in roots],
        "groups": groups,
        "unfinished": len(pending),
        "unreadable": unreadable,
    }
