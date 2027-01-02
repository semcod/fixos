"""Find program releases that a newer one replaced and that nothing names.

Installers keep each release in ``.../releases/<revision>`` and often never
remove one. Age does not prove that a release is unused: a unit, a launcher, a
container or a configuration file of another program can still name it. The
search for such names is wide, and an incomplete search removes nothing.
"""

from __future__ import annotations

import mmap
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

KEEP_NEWEST = 3
MIN_AGE_DAYS = 7
MAX_SECONDS = 100.0
STORE_ROOTS = (".local/share", ".local/state")
# Here every revision counts as a name, also without the path of its store.
CONFIGURATION_ROOTS = (".config", ".local/bin", "bin", "/etc/systemd/system")
_STORE_DEPTH = 4
# State below the first level is mostly evidence of finished work.
_DATA_DEPTH = {".local/share": 3, ".local/state": 0}
_MIN_RELEASES = 4
# A directory with more files is an archive of records, not configuration.
_ARCHIVE_FILES = 500
# Larger databases hold sessions of agents and search indexes.
_MAX_DATABASE_BYTES = 256 * 1024 * 1024
_DATABASE = re.compile(r"\.(?:db|sqlite3?)(?:-wal)?$")
_MAX_FILE_BYTES = 3 * 1024 * 1024
_STORE_NAME = re.compile(r"(?:^|[-_])releases$")
_RELEASE_NAME = re.compile(r"([0-9a-f]{12,64})(?:[-.].*)?")
_REVISION = re.compile(rb"(?<![0-9a-f])[0-9a-f]{12,64}(?![0-9a-f])")
_STORE_REVISION = re.compile(rb"releases/([0-9a-f]{12,64})(?![0-9a-f])")
_SETTINGS = frozenset(
    (
        ".json",
        ".toml",
        ".yaml",
        ".yml",
        ".conf",
        ".cfg",
        ".ini",
        ".env",
        ".sh",
        ".service",
        ".timer",
    )
)
_TEXT_SUFFIXES = _SETTINGS | {"", ".py", ".js", ".mjs"}
# Profiles of browsers and editors: large, and not used to start services.
_SKIPPED = frozenset(
    (
        "google-chrome",
        "Code - Insiders",
        "Devin",
        "qoder",
        "Antigravity",
        "google-chrome-headless",
        "chromium",
        "BraveSoftware",
        "Cursor",
        "Code",
    )
    + (
        "VSCodium",
        "Windsurf",
        "JetBrains",
        "Slack",
        "discord",
        "node_modules",
        ".git",
        "__pycache__",
    )
)


class SearchIncomplete(RuntimeError):
    """A place that can name a release was not searched completely."""


def _revision(name: str) -> str | None:
    match = _RELEASE_NAME.fullmatch(name)
    return match.group(1) if match else None


def _entries(directory: str) -> tuple[list[str], list[str], list[str]]:
    """Names of the directories, files and links in one directory."""
    directories, files, links = [], [], []
    with os.scandir(directory) as listing:
        for entry in listing:
            if entry.is_symlink():
                links.append(entry.name)
            elif entry.is_dir(follow_symlinks=False):
                directories.append(entry.name)
            else:
                files.append(entry.name)
    return directories, files, links


def find_stores(home: Path) -> list[Path]:
    """Directories named ``releases`` whose entries are mostly revisions."""
    stores = []
    pending = [(home / root, 0) for root in STORE_ROOTS]
    while pending:
        path, level = pending.pop()
        try:
            directories, _, _ = _entries(str(path))
        except OSError:
            continue
        revisions = [name for name in directories if _revision(name)]
        if _STORE_NAME.search(path.name) and len(revisions) >= _MIN_RELEASES:
            stores.append(path)
        elif level < _STORE_DEPTH:
            pending += [
                (path / name, level + 1)
                for name in directories
                if name not in _SKIPPED and not _revision(name)
            ]
    return sorted(stores)


def _read(path: str, pattern: re.Pattern[bytes]) -> set[str]:
    if _DATABASE.search(path):
        # Also in configuration, a database is a history: a bare revision is not a use.
        if not os.path.isfile(path) or not 0 < os.path.getsize(path) <= _MAX_DATABASE_BYTES:
            return set()
        with open(path, "rb") as handle, mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as data:
            return {value.decode() for value in _STORE_REVISION.findall(data)}
    suffixes = _TEXT_SUFFIXES if pattern is _REVISION else _SETTINGS
    if os.path.splitext(path)[1] not in suffixes or not os.path.isfile(path):
        return set()
    with open(path, "rb") as handle:
        head = handle.read(4096)
        # A compiled program can name a release in its interpreter line only.
        data = (
            head.partition(b"\n")[0]
            if b"\0" in head
            else head + handle.read(_MAX_FILE_BYTES)
        )
    return {value.decode() for value in pattern.findall(data)}


def _names(data: bytes) -> set[str]:
    return {value.decode() for value in _REVISION.findall(data)}


def _search_tree(
    root: Path,
    depth: int,
    pattern: re.Pattern[bytes],
    deadline: float,
    unreadable: list[str],
) -> set[str]:
    found: set[str] = set()
    pending = [(str(root), 0)]
    while pending:
        current, level = pending.pop()
        if time.monotonic() > deadline:
            raise SearchIncomplete(f"zabrakło czasu na {root}")
        try:
            directories, files, links = _entries(current)
        except FileNotFoundError:
            continue
        except PermissionError:
            unreadable.append(current)
            continue
        if len(files) > _ARCHIVE_FILES:
            files = []
        for name in links:
            try:
                found |= _names(os.fsencode(os.readlink(os.path.join(current, name))))
            except FileNotFoundError:
                continue
        for name in files:
            try:
                found |= _read(os.path.join(current, name), pattern)
            except FileNotFoundError:
                continue
            except PermissionError:
                unreadable.append(os.path.join(current, name))
        if level < depth:
            pending += [
                (os.path.join(current, name), level + 1)
                for name in directories
                if name not in _SKIPPED
            ]
    return found


def _processes(proc: Path = Path("/proc")) -> set[str]:
    found: set[str] = set()
    entries = [entry for entry in proc.iterdir() if entry.name.isdigit()]
    if not entries:
        raise SearchIncomplete("brak listy procesów")
    for entry in entries:
        for name in ("cmdline", "environ", "maps"):
            try:
                found |= _names((entry / name).read_bytes())
            except OSError:  # It ended, or it belongs to another user.
                continue
        for name in ("cwd", "exe"):
            try:
                found |= _names(os.fsencode(os.readlink(entry / name)))
            except OSError:
                continue
    return found


def _output(command: list[str], *, empty_error: str = "") -> bytes:
    if shutil.which(command[0]) is None:
        return b""
    try:
        result = subprocess.run(command, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise SearchIncomplete(f"{command[0]} nie odpowiedział") from error
    if result.returncode:
        if empty_error and empty_error in result.stderr.decode(errors="replace"):
            return b""
        raise SearchIncomplete(f"{command[0]} zwrócił błąd")
    return result.stdout


def _containers() -> set[str]:
    ids = _output(["docker", "ps", "-aq", "--no-trunc"]).decode().split()
    return _names(_output(["docker", "inspect", *ids])) - set(ids) if ids else set()


def used_revisions(
    home: Path, *, max_seconds: float = MAX_SECONDS
) -> tuple[set[str], list[str]]:
    """Revisions that a process, container, unit, file or link names.

    The second value lists places that this user may not read. A search that
    fails or takes too long raises ``SearchIncomplete``. Databases over 256 MiB,
    archives of records, source checkouts, data deeper than ``_DATA_DEPTH`` and the part of a file after 3 MiB are
    not searched.
    """
    unreadable: list[str] = []
    deadline = time.monotonic() + max_seconds
    tasks: list[Callable[[], set[str]]] = [
        _processes,
        _containers,
        lambda: _names(_output(["crontab", "-l"], empty_error="no crontab")),
    ]
    for root in CONFIGURATION_ROOTS:
        base = home / root
        if base.is_dir():
            tasks.append(
                lambda base=base: _search_tree(base, 8, _REVISION, deadline, unreadable)
            )
    for root in STORE_ROOTS:
        base = home / root
        if base.is_dir():
            tasks.append(
                lambda base=base: _search_tree(
                    base, 0, _STORE_REVISION, deadline, unreadable
                )
            )
            for child in base.iterdir():
                if (
                    child.is_dir()
                    and not child.is_symlink()
                    and child.name not in _SKIPPED
                ):
                    tasks.append(
                        lambda child=child, depth=_DATA_DEPTH[root]: _search_tree(
                            child, depth, _STORE_REVISION, deadline, unreadable
                        )
                    )
    found: set[str] = set()
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(task) for task in tasks]
        try:
            for future in futures:
                found |= future.result()
        except OSError as error:
            raise SearchIncomplete(f"nie można odczytać {error.filename}") from error
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
    return found, sorted(unreadable)


def _size(path: Path) -> int:
    total = 0
    for current, _, files in os.walk(path):
        for name in files:
            try:
                info = os.lstat(os.path.join(current, name))
            except OSError:
                continue
            total += info.st_blocks * 512 // max(info.st_nlink, 1)
    return total


def plan_store(
    store: Path, used: set[str], *, min_age_days: float = MIN_AGE_DAYS
) -> dict:
    """Split the entries of one store into kept and removable ones."""
    now = time.time()
    releases = []
    kept: dict[str, str] = {}
    for name in _entries(str(store))[0]:
        if _revision(name):
            releases.append((os.lstat(store / name).st_mtime, name))
        else:
            kept[name] = "nazwa nie jest rewizją"
    removable = []
    for index, (modified, name) in enumerate(sorted(releases, reverse=True)):
        revision = _revision(name) or ""
        if index < KEEP_NEWEST:
            kept[name] = "jedno z najnowszych"
        elif now - modified < min_age_days * 86400:
            kept[name] = "za młode"
        elif (store / name / ".git").exists():
            kept[name] = "kopia robocza Git"
        # Settings may shorten a revision, or give more of it than the name does.
        elif any(
            value.startswith(revision) or revision.startswith(value) for value in used
        ):
            kept[name] = "coś je wskazuje"
        else:
            removable.append(name)
    return {"store": str(store), "kept": kept, "removable": sorted(removable)}


def remove_release(store: Path, name: str) -> None:
    """Delete one release; installers often make its directories read-only."""
    path = store / name
    if not _revision(name) or path.is_symlink() or not path.is_dir():
        raise ValueError(f"not a release: {path}")
    for current, directories, _ in os.walk(path):
        os.chmod(current, 0o700)
        for child in directories:
            if not os.path.islink(os.path.join(current, child)):
                os.chmod(os.path.join(current, child), 0o700)
    shutil.rmtree(path)
