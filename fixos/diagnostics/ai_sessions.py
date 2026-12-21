"""Age-bounded retention scanner and opt-in cleaner for AI agent sessions."""

from __future__ import annotations

import os
import shutil
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

DEFAULT_AI_SESSIONS_RETENTION_DAYS = 30
AI_SESSION_SOURCES: tuple[str, ...] = ("codex", "antigravity", "claude")
_ANTIGRAVITY_SUFFIXES = frozenset({".db", ".pb"})


@dataclass(frozen=True)
class AiSessionCandidate:
    """One expired AI session partition or conversation transcript file."""

    source: str
    path: Path
    kind: str  # "day_partition" | "file"
    age_days: float
    newest_mtime: float
    apparent_bytes: int
    reclaimable_bytes: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "path": str(self.path),
            "kind": self.kind,
            "age_days": round(self.age_days, 2),
            "newest_mtime": self.newest_mtime,
            "apparent_bytes": self.apparent_bytes,
            "reclaimable_bytes": self.reclaimable_bytes,
        }


@dataclass
class AiSessionStoreReport:
    """Retention scan summary for one AI agent session store."""

    source: str
    label: str
    root: Path
    candidates: list[AiSessionCandidate] = field(default_factory=list)
    kept_count: int = 0
    skipped_open_count: int = 0
    apparent_bytes: int = 0
    reclaimable_bytes: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "label": self.label,
            "root": str(self.root),
            "candidate_count": len(self.candidates),
            "kept_count": self.kept_count,
            "skipped_open_count": self.skipped_open_count,
            "apparent_bytes": self.apparent_bytes,
            "reclaimable_bytes": self.reclaimable_bytes,
            "candidates": [candidate.as_dict() for candidate in self.candidates],
        }


@dataclass
class AiSessionCleanupResult:
    """Execution outcome of AI session cleanup."""

    dry_run: bool
    days: int
    removed_count: int = 0
    bytes_freed: int = 0
    skipped_open_count: int = 0
    errors: list[str] = field(default_factory=list)
    stores: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "dry_run": self.dry_run,
            "days": self.days,
            "removed_count": self.removed_count,
            "bytes_freed": self.bytes_freed,
            "skipped_open_count": self.skipped_open_count,
            "errors": list(self.errors),
            "stores": list(self.stores),
        }


def collect_open_paths(roots: Sequence[Path]) -> set[Path]:
    """Return resolved paths under ``roots`` currently open by running processes."""
    proc_root = Path("/proc")
    if not proc_root.is_dir():
        return set()
    normalized_roots: list[Path] = []
    for root in roots:
        try:
            normalized_roots.append(root.expanduser().resolve(strict=False))
        except OSError:
            continue
    if not normalized_roots:
        return set()

    opened: set[Path] = set()
    try:
        proc_entries = list(os.scandir(proc_root))
    except OSError:
        return set()
    for entry in proc_entries:
        if not entry.name.isdigit():
            continue
        fd_dir = Path(entry.path) / "fd"
        try:
            fds = list(os.scandir(fd_dir))
        except OSError:
            continue
        for fd in fds:
            try:
                target = os.readlink(fd.path)
            except OSError:
                continue
            if not target.startswith("/"):
                continue
            cleaned = target.removesuffix(" (deleted)")
            candidate = Path(cleaned)
            if any(candidate == root or root in candidate.parents for root in normalized_roots):
                opened.add(candidate)
    return opened


def _normalize_sources(sources: Sequence[str] | None) -> list[str]:
    if not sources:
        return list(AI_SESSION_SOURCES)
    requested = [s.strip().casefold() for s in sources if s and s.strip()]
    if not requested:
        return list(AI_SESSION_SOURCES)
    selected: list[str] = []
    for src in AI_SESSION_SOURCES:
        if any(tok == src or tok in src for tok in requested):
            selected.append(src)
    return selected


def _today() -> date:
    return datetime.now().astimezone().date()


def _is_open(path: Path, open_paths: set[Path]) -> bool:
    if not open_paths:
        return False
    try:
        resolved = path.resolve(strict=False)
    except OSError:
        resolved = path
    return resolved in open_paths


def _numeric_dirs(path: Path, width: int, low: int, high: int) -> list[tuple[int, Path]]:
    found: list[tuple[int, Path]] = []
    try:
        entries = list(os.scandir(path))
    except OSError:
        return found
    for entry in entries:
        name = entry.name
        if (
            len(name) == width
            and name.isdigit()
            and low <= int(name) <= high
            and entry.is_dir(follow_symlinks=False)
        ):
            found.append((int(name), Path(entry.path)))
    return sorted(found)


def _measure_partition(
    day_path: Path,
    root_dev: int,
    open_paths: set[Path],
) -> tuple[float, int, dict[tuple[int, int], tuple[int, int, int]], bool] | None:
    """Measure a Codex day partition; returns ``None`` if unsafe or ``open_hit=True``."""
    newest = 0.0
    apparent = 0
    inodes: dict[tuple[int, int], tuple[int, int, int]] = {}
    try:
        root_info = os.lstat(day_path)
    except OSError:
        return None
    if os.path.islink(day_path) or root_info.st_dev != root_dev:
        return None
    newest = root_info.st_mtime

    for current, dirs, files in os.walk(day_path, followlinks=False):
        for name in dirs:
            dpath = Path(current) / name
            try:
                info = os.lstat(dpath)
            except OSError:
                return None
            if os.path.islink(dpath) or info.st_dev != root_dev:
                return None
            newest = max(newest, info.st_mtime)
        for name in files:
            fpath = Path(current) / name
            try:
                info = os.lstat(fpath)
            except OSError:
                return None
            if os.path.islink(fpath) or info.st_dev != root_dev:
                return None
            if _is_open(fpath, open_paths):
                return newest, apparent, inodes, True
            newest = max(newest, info.st_mtime)
            key = (info.st_dev, info.st_ino)
            size, nlink, links = inodes.get(key, (info.st_size, info.st_nlink, 0))
            if links == 0:
                apparent += size
            inodes[key] = (size, nlink, links + 1)
    return newest, apparent, inodes, False


def _reclaimable_from_inode_map(inodes: dict[tuple[int, int], tuple[int, int, int]]) -> int:
    return sum(size for size, nlink, count in inodes.values() if count >= nlink)


def _scan_codex(
    root: Path,
    *,
    days: int,
    today: date,
    now_ts: float,
    open_paths: set[Path],
) -> AiSessionStoreReport | None:
    if not root.is_dir() or root.is_symlink():
        return None
    try:
        root_dev = os.lstat(root).st_dev
    except OSError:
        return None

    cutoff_day = today - timedelta(days=days)
    cutoff_mtime = now_ts - days * 86400.0
    candidates: list[AiSessionCandidate] = []
    per_cand_inodes: list[dict[tuple[int, int], tuple[int, int, int]]] = []
    kept = 0
    skipped_open = 0

    for year, year_path in _numeric_dirs(root, 4, 2000, 2100):
        for month, month_path in _numeric_dirs(year_path, 2, 1, 12):
            for day_num, day_path in _numeric_dirs(month_path, 2, 1, 31):
                try:
                    part_day = date(year, month, day_num)
                except ValueError:
                    continue
                if part_day >= cutoff_day:
                    kept += 1
                    continue
                measured = _measure_partition(day_path, root_dev, open_paths)
                if measured is None:
                    kept += 1
                    continue
                newest_mtime, apparent, inodes, open_hit = measured
                if open_hit:
                    skipped_open += 1
                    continue
                if newest_mtime >= cutoff_mtime:
                    kept += 1
                    continue
                age_days = max(0.0, (now_ts - newest_mtime) / 86400.0)
                reclaimable = _reclaimable_from_inode_map(inodes)
                candidates.append(
                    AiSessionCandidate(
                        source="codex",
                        path=day_path,
                        kind="day_partition",
                        age_days=age_days,
                        newest_mtime=newest_mtime,
                        apparent_bytes=apparent,
                        reclaimable_bytes=reclaimable,
                    )
                )
                per_cand_inodes.append(inodes)

    if not candidates and skipped_open == 0:
        return None
    return AiSessionStoreReport(
        source="codex",
        label="Codex CLI sessions (~/.codex/sessions)",
        root=root,
        candidates=candidates,
        kept_count=kept,
        skipped_open_count=skipped_open,
        apparent_bytes=sum(c.apparent_bytes for c in candidates),
        reclaimable_bytes=sum(c.reclaimable_bytes for c in candidates),
    )


def _scan_flat_files(
    *,
    source: str,
    label: str,
    root: Path,
    file_paths: Sequence[Path],
    days: int,
    now_ts: float,
    open_paths: set[Path],
) -> AiSessionStoreReport | None:
    if not root.is_dir() or root.is_symlink():
        return None
    try:
        root_dev = os.lstat(root).st_dev
    except OSError:
        return None
    cutoff_mtime = now_ts - days * 86400.0
    candidates: list[AiSessionCandidate] = []
    inode_counts: dict[tuple[int, int], int] = {}
    stats_by_path: list[tuple[Path, os.stat_result]] = []
    kept = 0
    skipped_open = 0

    for fpath in file_paths:
        try:
            info = os.lstat(fpath)
        except OSError:
            continue
        if fpath.is_symlink() or not os.path.isfile(fpath) or info.st_dev != root_dev:
            continue
        if _is_open(fpath, open_paths):
            skipped_open += 1
            continue
        if info.st_mtime >= cutoff_mtime:
            kept += 1
            continue
        key = (info.st_dev, info.st_ino)
        inode_counts[key] = inode_counts.get(key, 0) + 1
        stats_by_path.append((fpath, info))

    for fpath, info in stats_by_path:
        key = (info.st_dev, info.st_ino)
        reclaimable = info.st_size if inode_counts[key] >= info.st_nlink else 0
        age_days = max(0.0, (now_ts - info.st_mtime) / 86400.0)
        candidates.append(
            AiSessionCandidate(
                source=source,
                path=fpath,
                kind="file",
                age_days=age_days,
                newest_mtime=info.st_mtime,
                apparent_bytes=info.st_size,
                reclaimable_bytes=reclaimable,
            )
        )

    candidates.sort(key=lambda item: item.reclaimable_bytes, reverse=True)
    if not candidates and skipped_open == 0:
        return None
    return AiSessionStoreReport(
        source=source,
        label=label,
        root=root,
        candidates=candidates,
        kept_count=kept,
        skipped_open_count=skipped_open,
        apparent_bytes=sum(c.apparent_bytes for c in candidates),
        reclaimable_bytes=sum(c.reclaimable_bytes for c in candidates),
    )


def _antigravity_files(root: Path) -> list[Path]:
    if not root.is_dir() or root.is_symlink():
        return []
    found: list[Path] = []
    try:
        entries = list(os.scandir(root))
    except OSError:
        return found
    for entry in entries:
        p = Path(entry.path)
        if p.suffix.lower() in _ANTIGRAVITY_SUFFIXES and entry.is_file(follow_symlinks=False):
            found.append(p)
    return sorted(found)


def _claude_files(root: Path) -> list[Path]:
    if not root.is_dir() or root.is_symlink():
        return []
    found: list[Path] = []
    try:
        project_dirs = list(os.scandir(root))
    except OSError:
        return found
    for proj in project_dirs:
        if not proj.is_dir(follow_symlinks=False):
            continue
        try:
            files = list(os.scandir(proj.path))
        except OSError:
            continue
        for entry in files:
            p = Path(entry.path)
            if p.suffix.lower() == ".jsonl" and entry.is_file(follow_symlinks=False):
                found.append(p)
    return sorted(found)


def scan_ai_sessions(
    days: int = DEFAULT_AI_SESSIONS_RETENTION_DAYS,
    *,
    sources: Sequence[str] | None = None,
    home: Path | None = None,
    today: date | None = None,
    now: float | None = None,
    open_paths: set[Path] | None = None,
) -> list[AiSessionStoreReport]:
    """Scan Codex, Antigravity CLI, and Claude session stores for expired items."""
    if int(days) < 1:
        raise ValueError("days must be >= 1")
    days_int = int(days)
    base = (home or Path.home()).expanduser()
    now_ts = time.time() if now is None else float(now)
    today_day = _today() if today is None else today
    selected_sources = _normalize_sources(sources)

    codex_root = base / ".codex" / "sessions"
    ag_root = base / ".gemini" / "antigravity-cli" / "conversations"
    claude_root = base / ".claude" / "projects"

    scan_roots: list[Path] = []
    if "codex" in selected_sources:
        scan_roots.append(codex_root)
    if "antigravity" in selected_sources:
        scan_roots.append(ag_root)
    if "claude" in selected_sources:
        scan_roots.append(claude_root)
    live_open = collect_open_paths(scan_roots) if open_paths is None else open_paths

    reports: list[AiSessionStoreReport] = []
    if "codex" in selected_sources:
        codex_rep = _scan_codex(
            codex_root, days=days_int, today=today_day, now_ts=now_ts, open_paths=live_open
        )
        if codex_rep is not None:
            reports.append(codex_rep)

    if "antigravity" in selected_sources:
        ag_rep = _scan_flat_files(
            source="antigravity",
            label="Antigravity CLI conversations (~/.gemini/antigravity-cli/conversations)",
            root=ag_root,
            file_paths=_antigravity_files(ag_root),
            days=days_int,
            now_ts=now_ts,
            open_paths=live_open,
        )
        if ag_rep is not None:
            reports.append(ag_rep)

    if "claude" in selected_sources:
        claude_rep = _scan_flat_files(
            source="claude",
            label="Claude Code project transcripts (~/.claude/projects)",
            root=claude_root,
            file_paths=_claude_files(claude_root),
            days=days_int,
            now_ts=now_ts,
            open_paths=live_open,
        )
        if claude_rep is not None:
            reports.append(claude_rep)

    reports.sort(key=lambda rep: rep.reclaimable_bytes, reverse=True)
    return reports


def _partition_has_open_descendant(day_path: Path, open_paths: set[Path]) -> bool:
    if not open_paths:
        return False
    try:
        resolved_day = day_path.resolve(strict=False)
    except OSError:
        resolved_day = day_path
    return any(p == resolved_day or resolved_day in p.parents for p in open_paths)


def clean_ai_sessions(
    reports: Sequence[AiSessionStoreReport],
    *,
    days: int = DEFAULT_AI_SESSIONS_RETENTION_DAYS,
    dry_run: bool = False,
    open_paths: set[Path] | None = None,
) -> AiSessionCleanupResult:
    """Remove expired AI session items while guarding symlinks and open files."""
    if dry_run:
        return AiSessionCleanupResult(
            dry_run=True,
            days=int(days),
            removed_count=0,
            bytes_freed=sum(rep.reclaimable_bytes for rep in reports),
            skipped_open_count=sum(rep.skipped_open_count for rep in reports),
            stores=[rep.as_dict() for rep in reports],
        )

    live_open = collect_open_paths([rep.root for rep in reports]) if open_paths is None else open_paths
    removed = 0
    freed = 0
    skipped_open = sum(rep.skipped_open_count for rep in reports)
    errors: list[str] = []

    for rep in reports:
        for cand in rep.candidates:
            if cand.path.is_symlink():
                errors.append(f"{cand.path}: symlink refused")
                continue
            if cand.kind == "day_partition":
                if _partition_has_open_descendant(cand.path, live_open):
                    skipped_open += 1
                    continue
                try:
                    shutil.rmtree(cand.path)
                    removed += 1
                    freed += cand.reclaimable_bytes
                except OSError as exc:
                    errors.append(f"{cand.path}: {exc}")
                    continue
                for parent in (cand.path.parent, cand.path.parent.parent):
                    if parent == rep.root:
                        break
                    try:
                        parent.rmdir()
                    except OSError:
                        break
            else:
                if _is_open(cand.path, live_open):
                    skipped_open += 1
                    continue
                try:
                    cand.path.unlink()
                    removed += 1
                    freed += cand.reclaimable_bytes
                except OSError as exc:
                    errors.append(f"{cand.path}: {exc}")

    return AiSessionCleanupResult(
        dry_run=False,
        days=int(days),
        removed_count=removed,
        bytes_freed=freed,
        skipped_open_count=skipped_open,
        errors=errors,
        stores=[rep.as_dict() for rep in reports],
    )
