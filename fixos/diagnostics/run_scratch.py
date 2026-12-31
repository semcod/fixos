"""Find and remove test leftovers of finished `wellman run` invocations.

Every `wellman run` keeps a private directory
`<checkout>/.subactor/cache/execution/<run-id>/` with a `context.json` record
and a `tmp` directory. Nothing removes `tmp`, so test leftovers accumulate.
Only test directories with a known name in `tmp` of old, finished runs are
candidates. The record and every other file stay.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fixos.diagnostics.venv_cleanup import active_paths

SCHEMA = "wellman.project-execution/v1"
FINISHED = frozenset({"succeeded", "failed", "interrupted"})
_RUN_ID = re.compile(r"[0-9a-f]{32}")
_TEST_NAME = re.compile(r"pytest-of-.+|(?:[a-z0-9]+-)+pytest-.+|playwright-artifacts-.+")
_CACHE = ".subactor/cache/execution"
_CHECKOUTS = ("", ".worktrees/*/", ".subactor/recovery/*/")
_MAX_RECORD_BYTES = 64 * 1024
_WORKERS = 4


def _is_directory(path: Path) -> bool:
    try:
        return stat.S_ISDIR(path.lstat().st_mode)
    except OSError:
        return False


def _caches(root: Path) -> list[Path]:
    """Caches of a repository, an organisation folder or a workspace of them."""
    found = set()
    for level in ("", "*/", "*/*/"):
        for checkout in _CHECKOUTS:
            for path in root.glob(f"{level}{checkout}{_CACHE}"):
                parts = path.relative_to(root).parts
                steps = [root.joinpath(*parts[: n + 1]) for n in range(len(parts))]
                if all(_is_directory(step) for step in steps):
                    found.add(path)
    return sorted(found)


def _finished_at(run: Path) -> datetime | None:
    """Return when the run ended, or None when its record does not prove it."""
    record = run / "context.json"
    try:
        info = record.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_RECORD_BYTES:
            return None
        data = json.loads(record.read_text(encoding="utf-8"))
        if (
            data["schema"] != SCHEMA
            or data["run_id"] != run.name
            or data["status"] not in FINISHED
        ):
            return None
        finished = datetime.fromisoformat(data["finished_at"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return finished if finished.tzinfo else None


def _measure(path: Path) -> int | None:
    """Allocated bytes that removal frees, or None for a tree that must stay."""
    seen: dict[tuple[int, int], list[int]] = {}
    pending, total = [path], 0
    try:
        device = path.parent.lstat().st_dev
    except OSError:
        return None
    while pending:
        current = pending.pop()
        try:
            info = current.lstat()
            if info.st_dev != device or info.st_uid != os.getuid():
                return None
            total += info.st_blocks * 512
            with os.scandir(current) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(Path(entry.path))
                        continue
                    info = entry.stat(follow_symlinks=False)
                    if info.st_nlink == 1:
                        total += info.st_blocks * 512
                    else:
                        links = seen.setdefault((info.st_dev, info.st_ino), [0, info.st_nlink, info.st_blocks * 512])
                        links[0] += 1
        except PermissionError:
            # Tests create directories without read permission; their size is unknown.
            continue
        except OSError:
            return None
    return total + sum(size for count, needed, size in seen.values() if count == needed)


def _in_use(paths: set[Path]) -> set[str]:
    """Every path that a visible process uses, together with its parents."""
    return {str(parent) for path in paths for parent in (path, *path.parents)}


def scan_runs(root: Path, days: int = 7, *, now: datetime | None = None) -> dict:
    """List removable test leftovers below `root`. Read-only."""
    if days < 1:
        raise ValueError("Okres musi wynosić co najmniej 1 dzień")
    if not hasattr(os, "getuid"):
        raise ValueError("Polecenie działa tylko w systemach POSIX")
    root = Path(root).expanduser().resolve(strict=True)
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    used = _in_use(active_paths()[0])
    candidates, kept = [], []
    counts = {"runs": 0, "recent": 0, "unproven": 0}
    for cache in _caches(root):
        try:
            runs = sorted(entry.path for entry in os.scandir(cache) if _RUN_ID.fullmatch(entry.name))
        except OSError:
            continue
        for run in map(Path, runs):
            scratch = run / "tmp"
            if not _is_directory(run) or not _is_directory(scratch):
                continue
            counts["runs"] += 1
            try:
                names = sorted(os.listdir(scratch))
            except OSError:
                counts["unproven"] += 1
                continue
            if not names:
                continue
            finished = _finished_at(run)
            if finished is None:
                counts["unproven"] += 1
                continue
            if finished > cutoff:
                counts["recent"] += 1
                continue
            for name in names:
                path = scratch / name
                if not _TEST_NAME.fullmatch(name) or not _is_directory(path):
                    kept.append({"path": str(path), "reason": "other-name"})
                elif str(path) in used:
                    kept.append({"path": str(path), "reason": "in-use"})
                else:
                    candidates.append((path, finished))
    items = []
    with ThreadPoolExecutor(max_workers=_WORKERS) as pool:
        sizes = pool.map(lambda candidate: _measure(candidate[0]), candidates)
        for (path, finished), size in zip(candidates, sizes, strict=True):
            if size is None:
                kept.append({"path": str(path), "reason": "not-ours-or-unreadable"})
            else:
                items.append({"path": str(path), "bytes": size, "finished_at": finished.isoformat()})
    items.sort(key=lambda item: (-item["bytes"], item["path"]))
    return {
        "schema": "fixos.run-scratch/v1",
        "root": str(root),
        "days": days,
        **counts,
        "bytes": sum(item["bytes"] for item in items),
        "items": items,
        "kept": kept,
    }


def _remove_tree(path: Path) -> None:
    def unlock(function, name, _error):
        # A test can leave a directory without write permission. Unlock only
        # real directories inside the selected tree, then try once more.
        for target in (Path(name).parent, Path(name)):
            if target.is_relative_to(path) and _is_directory(target):
                os.chmod(target, 0o700)
        if function in (os.open, os.scandir, os.lstat):
            shutil.rmtree(name)
        else:
            function(name)

    shutil.rmtree(path, onerror=unlock)


def remove_runs(report: dict) -> Iterator[tuple[dict, str]]:
    """Check each listed directory again and remove it; yield its error or ''."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=report["days"])
    used = _in_use(active_paths()[0])
    for item in report["items"]:
        path = Path(item["path"])
        run = path.parent.parent
        finished = _finished_at(run)
        if (
            path.parent.name != "tmp"
            or not _RUN_ID.fullmatch(run.name)
            or not _TEST_NAME.fullmatch(path.name)
            or not all(_is_directory(step) for step in (run, path.parent, path))
            or finished is None
            or finished > cutoff
        ):
            yield item, "stan zmienił się po skanowaniu"
        elif str(path) in used:
            yield item, "w użyciu"
        else:
            try:
                _remove_tree(path)
            except OSError as error:
                yield item, str(error)
            else:
                yield item, ""
