"""Find and remove profiles that headless Chrome left behind.

Chrome started with ``--headless`` and without ``--user-data-dir`` makes a
profile ``scoped_dir*`` in ``~/.config/google-chrome-headless`` and a cache of
the same name in ``~/.cache/google-chrome-headless``. It leaves the cache after
every run and the profile after a crash. No later run uses them again.
"""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import stat
import time
from contextlib import closing
from pathlib import Path

ROOTS = (".cache/google-chrome-headless", ".config/google-chrome-headless")
MIN_AGE_SECONDS = 24 * 60 * 60
_NAME = re.compile(r"scoped_dir\w+")
_ACCOUNT_DATA = (
    ("Default/Login Data", "logins"),
    ("Default/Cookies", "cookies"),
    ("Default/Network/Cookies", "cookies"),
)


def names_in_use(proc: Path = Path("/proc")) -> set[str] | None:
    """Profile names that a process names or keeps open; None when unknown.

    The cache shares the name of its profile, so one name protects both.
    """
    names: set[str] = set()
    try:
        entries = [entry for entry in proc.iterdir() if entry.name.isdigit()]
    except OSError:
        return None
    if not entries:
        return None
    for entry in entries:
        try:
            names.update(_NAME.findall((entry / "cmdline").read_bytes().decode("utf-8", "replace")))
        except OSError:
            pass
        links = [entry / "cwd"]
        try:
            links.extend((entry / "fd").iterdir())
        except OSError:
            pass
        for link in links:
            try:
                names.update(_NAME.findall(os.readlink(link)))
            except OSError:
                continue
    return names


def _holds_account_data(profile: Path) -> bool:
    """True when the profile has saved passwords or cookies, or cannot prove otherwise."""
    for relative, table in _ACCOUNT_DATA:
        database = profile / relative
        try:
            if database.stat().st_size == 0:
                continue
            uri = f"{database.absolute().as_uri()}?mode=ro&immutable=1"
            with closing(sqlite3.connect(uri, uri=True)) as connection:
                # Table names come from the constant above.
                if connection.execute(f"SELECT EXISTS(SELECT 1 FROM {table})").fetchone()[0]:  # noqa: S608
                    return True
        except FileNotFoundError:
            continue
        except (OSError, sqlite3.Error):
            return True
    return False


def _measure(profile: Path, cutoff: float) -> int | None:
    """Allocated bytes of an old tree, or None when it must stay."""
    total = 0
    try:
        top = profile.lstat()
        if not stat.S_ISDIR(top.st_mode) or top.st_uid != os.getuid():
            return None
        pending = [profile]
        while pending:
            current = pending.pop()
            info = current.lstat()
            if info.st_dev != top.st_dev or info.st_mtime > cutoff:
                return None
            total += info.st_blocks * 512
            with os.scandir(current) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(Path(entry.path))
                        continue
                    info = entry.stat(follow_symlinks=False)
                    if info.st_mtime > cutoff:
                        return None
                    total += info.st_blocks * 512
    except OSError:
        return None
    return total


def _real_directory(home: Path, root: Path) -> bool:
    current = home
    for part in root.relative_to(home).parts:
        current = current / part
        try:
            if not stat.S_ISDIR(current.lstat().st_mode):
                return False
        except OSError:
            return False
    return True


def scan(home: Path | None = None, *, proc: Path = Path("/proc"), now: float | None = None) -> list[dict]:
    """Abandoned profiles in each root. Read-only; empty when the use is unknown."""
    home = home or Path.home()
    used = names_in_use(proc) if hasattr(os, "getuid") else None
    if used is None:
        return []
    cutoff = (time.time() if now is None else now) - MIN_AGE_SECONDS
    found = []
    for relative in ROOTS:
        root = home / relative
        if not _real_directory(home, root):
            continue
        try:
            names = sorted(name for name in os.listdir(root) if _NAME.fullmatch(name))
        except OSError:
            continue
        for name in names:
            if name in used:
                continue
            size = _measure(root / name, cutoff)
            if size is not None and not _holds_account_data(root / name):
                found.append({"path": root / name, "size_bytes": size})
    return found


def remove(home: Path | None = None, *, proc: Path = Path("/proc")) -> tuple[int, int, list[str]]:
    """Remove what a fresh scan finds; return the count, the bytes and the errors."""
    removed, freed, errors = 0, 0, []
    for item in scan(home, proc=proc):
        try:
            shutil.rmtree(item["path"])
        except OSError as error:
            errors.append(f"{item['path']}: {error}")
            continue
        removed += 1
        freed += item["size_bytes"]
    return removed, freed, errors
