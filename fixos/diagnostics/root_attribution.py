"""Bounded, read-only attribution of root filesystem usage and cleanup planning.

The module never deletes files, truncates logs, reloads services or calls a
package manager.  It measures what it can see, records explicit partial,
permission-denied and timed-out scopes, inspects the effective logrotate and
systemd-journald retention policy, and returns approval-gated cleanup
candidates whose reclaimable size is always labelled as an estimate.
"""

from __future__ import annotations

import fnmatch
import os
import re
import stat
import time
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "fixos.root-attribution/v1"
SCHEMA_ROTATION = "fixos.root-attribution.rotation/v1"

DEFAULT_DEADLINE_SECONDS = 20.0
DEFAULT_MAX_ENTRIES = 200_000
DEFAULT_UNATTRIBUTED_ALERT_BYTES = 1_000_000_000

STATUS_COMPLETE = "complete"
STATUS_PARTIAL = "partial"
STATUS_PERMISSION_DENIED = "permission-denied"
STATUS_TIMED_OUT = "timed-out"
STATUS_BUDGET_EXHAUSTED = "budget-exhausted"
STATUS_MISSING = "missing"
STATUS_UNREADABLE = "unreadable"

TOP_LEVEL_OWNERS: tuple[tuple[str, str], ...] = (
    ("usr", "usr"),
    ("var", "var"),
    ("home", "home"),
    ("opt", "opt"),
    ("srv", "srv"),
    ("root", "root"),
    ("tmp", "tmp"),
    ("etc", "etc"),
)

# Sub-owners are already counted inside their parent owner; they are reported
# separately only to make the dominant contributors visible.
SUB_OWNERS: tuple[tuple[str, str, str], ...] = (
    ("docker", "var/lib/docker", "var"),
    ("journald", "var/log/journal", "var"),
    ("pods", "var/log/pods", "var"),
    ("snapd", "var/lib/snapd", "var"),
    ("apport", "var/lib/apport", "var"),
    ("kdump", "var/crash", "var"),
    ("syslog", "var/log/syslog", "var"),
)

SYSLOG_CANDIDATES: tuple[str, ...] = (
    "var/log/syslog",
    "var/log/messages",
    "var/log/kern.log",
    "var/log/auth.log",
)

_SIZE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([KMGTPE]?)\s*$", re.IGNORECASE)
_SIZE_UNITS = {
    "": 1,
    "K": 1024,
    "M": 1024**2,
    "G": 1024**3,
    "T": 1024**4,
    "P": 1024**5,
    "E": 1024**6,
}


def _now(now: datetime | None = None) -> datetime:
    return now or datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _age_days(mtime: float, now: datetime) -> float | None:
    try:
        return max(0.0, (now.timestamp() - mtime) / 86400.0)
    except (OSError, OverflowError, ValueError):
        return None


def _allocated_bytes(info: os.stat_result) -> int:
    blocks = getattr(info, "st_blocks", None)
    if blocks is None:
        return int(info.st_size)
    return int(blocks) * 512


def _owner_record(
    owner: str,
    path: Path,
    *,
    subset_of: str | None,
    measurement: dict,
) -> dict:
    return {
        "owner": owner,
        "path": str(path),
        "subset_of": subset_of,
        "kind": measurement["kind"],
        **{
            key: measurement[key]
            for key in (
                "status",
                "complete",
                "partial",
                "timed_out",
                "budget_exhausted",
                "permission_denied",
                "missing",
                "logical_bytes",
                "allocated_bytes",
                "files",
                "directories",
                "entries",
                "mounts_skipped",
                "symlinks_skipped",
                "error_samples",
            )
        },
    }


def _empty_measurement(kind: str, status: str) -> dict:
    return {
        "kind": kind,
        "status": status,
        "complete": status == STATUS_COMPLETE,
        "partial": status != STATUS_COMPLETE,
        "timed_out": status == STATUS_TIMED_OUT,
        "budget_exhausted": status == STATUS_BUDGET_EXHAUSTED,
        "permission_denied": status in {STATUS_PERMISSION_DENIED, STATUS_UNREADABLE},
        "missing": status in {STATUS_MISSING, STATUS_UNREADABLE},
        "logical_bytes": 0,
        "allocated_bytes": 0,
        "files": 0,
        "directories": 0,
        "entries": 0,
        "mounts_skipped": 0,
        "symlinks_skipped": 0,
        "error_samples": [],
    }


def _measure_path(
    path: Path,
    *,
    device: int | None,
    deadline: float,
    remaining_entries: int,
) -> dict:
    """Measure one path without following links or crossing filesystems."""

    try:
        root_info = path.lstat()
    except FileNotFoundError:
        return _empty_measurement("missing", STATUS_MISSING)
    except PermissionError:
        return _empty_measurement("unreadable", STATUS_PERMISSION_DENIED)
    except OSError:
        return _empty_measurement("unreadable", STATUS_UNREADABLE)

    if stat.S_ISLNK(root_info.st_mode):
        measurement = _empty_measurement("symlink", STATUS_COMPLETE)
        measurement["symlinks_skipped"] = 1
        return measurement
    if stat.S_ISREG(root_info.st_mode):
        measurement = _empty_measurement("file", STATUS_COMPLETE)
        measurement["logical_bytes"] = int(root_info.st_size)
        measurement["allocated_bytes"] = _allocated_bytes(root_info)
        measurement["files"] = 1
        measurement["entries"] = 1
        return measurement
    if not stat.S_ISDIR(root_info.st_mode):
        return _empty_measurement("other", STATUS_COMPLETE)

    measurement = _empty_measurement("directory", STATUS_COMPLETE)
    if device is None:
        device = root_info.st_dev
    if root_info.st_dev != device:
        measurement["mounts_skipped"] = 1
        return measurement

    pending = [path]
    seen_directories: set[tuple[int, int]] = set()
    seen_files: set[tuple[int, int]] = set()
    permission_denied = 0
    errors = 0
    timed_out = False
    budget_exhausted = False
    entries = 0

    while pending:
        if time.monotonic() >= deadline:
            timed_out = True
            break
        directory = pending.pop()
        try:
            directory_info = directory.lstat()
            if not stat.S_ISDIR(directory_info.st_mode):
                continue
            if directory_info.st_dev != device:
                measurement["mounts_skipped"] += 1
                continue
            identity = (directory_info.st_dev, directory_info.st_ino)
            if identity in seen_directories:
                continue
            seen_directories.add(identity)
            with os.scandir(directory) as entries_iter:
                for entry in entries_iter:
                    if time.monotonic() >= deadline:
                        timed_out = True
                        break
                    if entries >= remaining_entries:
                        budget_exhausted = True
                        break
                    entries += 1
                    try:
                        info = entry.stat(follow_symlinks=False)
                        if stat.S_ISLNK(info.st_mode):
                            measurement["symlinks_skipped"] += 1
                            continue
                        if info.st_dev != device:
                            measurement["mounts_skipped"] += 1
                            continue
                        if stat.S_ISDIR(info.st_mode):
                            pending.append(Path(entry.path))
                            measurement["directories"] += 1
                            continue
                        if not stat.S_ISREG(info.st_mode):
                            continue
                        key = (info.st_dev, info.st_ino)
                        if key in seen_files:
                            continue
                        seen_files.add(key)
                        measurement["files"] += 1
                        measurement["logical_bytes"] += int(info.st_size)
                        measurement["allocated_bytes"] += _allocated_bytes(info)
                    except PermissionError:
                        permission_denied += 1
                        if len(measurement["error_samples"]) < 20:
                            measurement["error_samples"].append(
                                {"path": entry.path, "error": "permission-denied"}
                            )
                    except OSError:
                        errors += 1
                        if len(measurement["error_samples"]) < 20:
                            measurement["error_samples"].append(
                                {"path": entry.path, "error": "os-error"}
                            )
        except PermissionError:
            permission_denied += 1
            if len(measurement["error_samples"]) < 20:
                measurement["error_samples"].append(
                    {"path": str(directory), "error": "permission-denied"}
                )
        except OSError:
            errors += 1
            if len(measurement["error_samples"]) < 20:
                measurement["error_samples"].append(
                    {"path": str(directory), "error": "os-error"}
                )
        if timed_out or budget_exhausted:
            break

    measurement["entries"] = entries
    measurement["permission_denied"] = permission_denied
    measurement["timed_out"] = timed_out
    measurement["budget_exhausted"] = budget_exhausted
    total_errors = permission_denied + errors
    if timed_out:
        measurement["status"] = STATUS_TIMED_OUT
    elif budget_exhausted:
        measurement["status"] = STATUS_BUDGET_EXHAUSTED
    elif permission_denied and not errors:
        measurement["status"] = STATUS_PERMISSION_DENIED
    elif total_errors:
        measurement["status"] = STATUS_PARTIAL
    else:
        measurement["status"] = STATUS_COMPLETE
    measurement["complete"] = measurement["status"] == STATUS_COMPLETE
    measurement["partial"] = not measurement["complete"]
    return measurement


def _filesystem_usage(root: Path) -> dict:
    try:
        statvfs = os.statvfs(root)
    except OSError as error:
        return {
            "status": STATUS_UNREADABLE,
            "error": type(error).__name__,
            "total_bytes": None,
            "used_bytes": None,
            "available_bytes": None,
            "reserved_bytes": None,
            "used_percent": None,
        }
    block = statvfs.f_frsize or statvfs.f_bsize
    total = statvfs.f_blocks * block
    free = statvfs.f_bfree * block
    available = statvfs.f_bavail * block
    used = total - free
    return {
        "status": STATUS_COMPLETE,
        "total_bytes": total,
        "used_bytes": used,
        "available_bytes": available,
        "reserved_bytes": free - available,
        "used_percent": round(100.0 * used / total, 2) if total else None,
    }


def attribute_root_usage(
    root: str | Path = "/",
    *,
    deadline_seconds: float = DEFAULT_DEADLINE_SECONDS,
    max_entries: int = DEFAULT_MAX_ENTRIES,
    filesystem: dict | None = None,
    now: datetime | None = None,
) -> dict:
    """Attribute root filesystem usage to major owners without mutation."""

    root_path = Path(os.path.abspath(os.path.expanduser(str(root))))
    try:
        root_info = root_path.stat()
    except OSError as error:
        raise ValueError(f"Katalog wejściowy niedostępny: {root_path}") from error
    if not stat.S_ISDIR(root_info.st_mode):
        raise ValueError(f"Katalog wejściowy nie jest katalogiem: {root_path}")

    remaining = max(0, int(max_entries))
    # Split the total budget so a single slow owner cannot starve the rest.
    top_budget = max(0.0, deadline_seconds) / 2 / max(1, len(TOP_LEVEL_OWNERS))
    sub_budget = max(0.0, deadline_seconds) / 2 / max(1, len(SUB_OWNERS))
    owners = []
    for name, relative in TOP_LEVEL_OWNERS:
        measurement = _measure_path(
            root_path / relative,
            device=root_info.st_dev,
            deadline=time.monotonic() + top_budget,
            remaining_entries=remaining,
        )
        remaining = max(0, remaining - measurement["entries"])
        owners.append(
            _owner_record(name, root_path / relative, subset_of=None, measurement=measurement)
        )

    sub_owners = []
    for name, relative, parent in SUB_OWNERS:
        measurement = _measure_path(
            root_path / relative,
            device=root_info.st_dev,
            deadline=time.monotonic() + sub_budget,
            remaining_entries=remaining,
        )
        remaining = max(0, remaining - measurement["entries"])
        sub_owners.append(
            _owner_record(
                name, root_path / relative, subset_of=parent, measurement=measurement
            )
        )

    usage = filesystem if filesystem is not None else _filesystem_usage(root_path)
    used_bytes = usage.get("used_bytes")
    attributed_bytes = sum(owner["allocated_bytes"] for owner in owners)
    unattributed_bytes = (
        max(0, int(used_bytes) - attributed_bytes)
        if isinstance(used_bytes, int)
        else None
    )
    over_attributed_bytes = (
        max(0, attributed_bytes - int(used_bytes))
        if isinstance(used_bytes, int)
        else None
    )

    blocked = [
        {"owner": owner["owner"], "path": owner["path"], "status": owner["status"]}
        for owner in (*owners, *sub_owners)
        if owner["partial"]
    ]
    limitations = []
    if blocked:
        limitations.append(
            "Pomiary częściowe/zablokowane: "
            + ", ".join(f"{item['owner']}={item['status']}" for item in blocked)
        )
    if unattributed_bytes:
        limitations.append(
            "Część zajętości głównego systemu plików nie została przypisana do "
            "mierzalnych właścicieli; to pozostałość, nie zmierzona kategoria."
        )
    if over_attributed_bytes:
        limitations.append(
            "Suma właścicieli przekracza zajętość systemu plików; traktuj wynik "
            "jako przybliżony (możliwe nakładanie się lub zmiana w trakcie skanu)."
        )

    moment = _now(now)
    return {
        "schema": SCHEMA,
        "observed_at": _iso(moment),
        "root": str(root_path),
        "filesystem": usage,
        "owners": owners,
        "sub_owners": sub_owners,
        "attributed_bytes": attributed_bytes,
        "unattributed_bytes": unattributed_bytes,
        "over_attributed_bytes": over_attributed_bytes,
        "blocked_measurements": blocked,
        "limitations": limitations,
        "data_mutations": 0,
    }


def _read_text(path: Path) -> tuple[str | None, str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace"), STATUS_COMPLETE
    except FileNotFoundError:
        return None, STATUS_MISSING
    except PermissionError:
        return None, STATUS_PERMISSION_DENIED
    except OSError:
        return None, STATUS_UNREADABLE


def _parse_size(raw: str) -> int | None:
    value = raw.strip()
    if value.lower() in {"infinity", "inf", "none"}:
        return None
    match = _SIZE_RE.match(value)
    if not match:
        return None
    number, unit = match.groups()
    return int(float(number) * _SIZE_UNITS[unit.upper()])


def _strip_comment(line: str) -> str:
    return line.split("#", 1)[0].strip()


def _logrotate_blocks(text: str) -> tuple[dict, list[dict]]:
    """Return global directives and pattern blocks from a logrotate file."""

    global_directives: dict[str, list[str]] = {}
    blocks: list[dict] = []
    header: list[str] = []
    current: dict | None = None
    depth = 0
    script_key: str | None = None
    for raw_line in text.splitlines():
        line = _strip_comment(raw_line)
        if not line:
            continue
        if current is None:
            if "{" in line:
                head = line.split("{", 1)[0].strip()
                if head:
                    header.extend(head.split())
                current = {"patterns": header, "directives": {}}
                header = []
                depth = 1 - line.split("{", 1)[1].count("}")
                if depth <= 0:
                    blocks.append(current)
                    current = None
                    depth = 0
                continue
            if line.startswith(('"', "/", "~")):
                header.extend(line.split())
                continue
            parts = line.split(None, 1)
            global_directives.setdefault(parts[0].lower(), []).append(
                parts[1].strip() if len(parts) > 1 else ""
            )
            continue
        if script_key is not None:
            if line.startswith("endscript"):
                script_key = None
            continue
        depth += line.count("{") - line.count("}")
        parts = line.split(None, 1)
        directive = parts[0].lower()
        if directive in {"postrotate", "prerotate", "firstaction", "lastaction"}:
            current["directives"][directive] = parts[1].strip() if len(parts) > 1 else ""
            script_key = directive
            continue
        if "}" in line:
            before = line.split("}", 1)[0].strip()
            if before and re.match(r"^[A-Za-z][\w-]*(\s|$)", before):
                inner = before.split(None, 1)
                current["directives"][inner[0].lower()] = (
                    inner[1].strip() if len(inner) > 1 else ""
                )
            if depth <= 0:
                blocks.append(current)
                current = None
                depth = 0
            continue
        if not re.match(r"^[A-Za-z][\w-]*(\s|$)", line):
            continue
        current["directives"][directive] = (
            parts[1].strip() if len(parts) > 1 else ""
        )
    if current is not None:
        blocks.append(current)
    return global_directives, blocks


def _logrotate_key(value: str) -> str:
    cleaned = value.strip().strip("\"'")
    return Path(cleaned).name.lower()


def _matches_log_pattern(patterns: list[str], target: str) -> bool:
    for pattern in patterns:
        if pattern == "~":
            continue
        if any(char in pattern for char in "*?["):
            if fnmatch.fnmatch(target, pattern) or fnmatch.fnmatch(
                str(Path(target).parent), pattern
            ):
                return True
        elif _logrotate_key(pattern) == target:
            return True
    return False


def _logrotate_sources(root: Path) -> tuple[list[tuple[str, Path]], list[str]]:
    sources: list[tuple[str, Path]] = []
    errors: list[str] = []
    main = root / "etc/logrotate.conf"
    if main.exists():
        sources.append(("main", main))
    drop_in = root / "etc/logrotate.d"
    if drop_in.is_dir():
        try:
            for entry in sorted(drop_in.iterdir(), key=lambda item: item.name):
                if entry.is_file() and not entry.name.startswith("."):
                    sources.append(("drop-in", entry))
        except OSError:
            errors.append(f"Nie można odczytać katalogu {drop_in}.")
    return sources, errors


def inspect_logrotate(root: Path) -> dict:
    sources, errors = _logrotate_sources(root)
    if not sources:
        return {
            "status": STATUS_MISSING,
            "files": [],
            "effective": {},
            "stanzas": [],
            "limitations": ["Brak /etc/logrotate.conf i /etc/logrotate.d."],
        }
    global_defaults: dict[str, str] = {}
    matching: list[dict] = []
    files: list[dict] = []
    status = STATUS_COMPLETE
    for kind, path in sources:
        text, read_status = _read_text(path)
        if text is None:
            files.append({"path": str(path), "kind": kind, "status": read_status})
            if read_status in {STATUS_PERMISSION_DENIED, STATUS_UNREADABLE}:
                status = read_status
            continue
        files.append({"path": str(path), "kind": kind, "status": STATUS_COMPLETE})
        directives, blocks = _logrotate_blocks(text)
        for key, values in directives.items():
            global_defaults[key] = values[-1]
        for block in blocks:
            matched = any(
                _matches_log_pattern(block["patterns"], _logrotate_key(target))
                for target in SYSLOG_CANDIDATES
            )
            if not matched:
                continue
            record = {
                "source": str(path),
                "patterns": block["patterns"],
                "directives": dict(block["directives"]),
            }
            matching.append(record)

    effective = dict(global_defaults)
    for stanza in matching:
        effective.update(stanza["directives"])
    return {
        "status": status,
        "files": files,
        "effective": effective,
        "effective_source": matching[-1]["source"] if matching else None,
        "stanzas": matching,
        "limitations": errors,
    }


def _journald_sources(root: Path) -> list[Path]:
    paths: list[Path] = []
    main = root / "etc/systemd/journald.conf"
    if main.exists():
        paths.append(main)
    drop_in = root / "etc/systemd/journald.conf.d"
    if drop_in.is_dir():
        try:
            paths.extend(
                sorted(
                    (
                        entry
                        for entry in drop_in.iterdir()
                        if entry.is_file() and entry.suffix == ".conf"
                    ),
                    key=lambda item: item.name,
                )
            )
        except OSError:
            pass
    return paths


def inspect_journald(root: Path) -> dict:
    sources = _journald_sources(root)
    files: list[dict] = []
    effective: dict[str, str] = {}
    status = STATUS_MISSING if not sources else STATUS_COMPLETE
    for path in sources:
        text, read_status = _read_text(path)
        files.append({"path": str(path), "status": read_status})
        if text is None:
            if read_status in {STATUS_PERMISSION_DENIED, STATUS_UNREADABLE}:
                status = read_status
            continue
        for raw_line in text.splitlines():
            line = _strip_comment(raw_line)
            if not line or line.startswith("[") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            effective[key.strip()] = value.strip()
    size_keys = {}
    for key in ("SystemMaxUse", "SystemKeepFree", "RuntimeMaxUse", "RuntimeKeepFree"):
        if key in effective:
            size_keys[key] = _parse_size(effective[key])
    return {
        "status": status,
        "files": files,
        "effective": effective,
        "sizes": size_keys,
        "limitations": [] if sources else ["Brak konfiguracji systemd-journald."],
    }


def _log_record(
    root: Path,
    relative: str,
    *,
    now: datetime,
    logrotate: dict,
    journald: dict,
) -> dict:
    path = root / relative
    record = {
        "name": Path(relative).name,
        "path": str(path),
        "present": False,
        "status": STATUS_MISSING,
        "current_bytes": 0,
        "current_allocated_bytes": 0,
        "current_age_days": None,
        "rotated_files": [],
        "rotated_bytes": 0,
        "rotated_allocated_bytes": 0,
        "rotation_history_span_days": None,
        "observed_rotation_bytes_per_day": None,
        "reclaimable_estimate_bytes": None,
        "estimate_basis": None,
    }
    try:
        info = path.lstat()
    except FileNotFoundError:
        info = None
    except PermissionError:
        record["status"] = STATUS_PERMISSION_DENIED
        info = None
    except OSError:
        record["status"] = STATUS_UNREADABLE
        info = None
    if info is not None:
        record["present"] = True
        record["status"] = STATUS_COMPLETE
        record["current_bytes"] = int(info.st_size)
        record["current_allocated_bytes"] = _allocated_bytes(info)
        record["current_age_days"] = _age_days(info.st_mtime, now)

    rotated: list[dict] = []
    if path.parent.is_dir():
        pattern = f"{path.name}.*"
        try:
            candidates = sorted(path.parent.glob(pattern), key=lambda item: item.name)
        except OSError:
            candidates = []
        for candidate in candidates:
            if not candidate.is_file() or candidate == path:
                continue
            try:
                rotated_info = candidate.lstat()
            except OSError:
                continue
            rotated.append(
                {
                    "path": str(candidate),
                    "logical_bytes": int(rotated_info.st_size),
                    "allocated_bytes": _allocated_bytes(rotated_info),
                    "age_days": _age_days(rotated_info.st_mtime, now),
                    "mtime": rotated_info.st_mtime,
                }
            )
    record["rotated_files"] = sorted(
        rotated, key=lambda item: item["mtime"], reverse=True
    )
    record["rotated_bytes"] = sum(item["logical_bytes"] for item in rotated)
    record["rotated_allocated_bytes"] = sum(
        item["allocated_bytes"] for item in rotated
    )
    if len(rotated) >= 2:
        stamps = [item["mtime"] for item in rotated]
        span = (max(stamps) - min(stamps)) / 86400.0
        record["rotation_history_span_days"] = round(span, 3)
        if span > 0:
            record["observed_rotation_bytes_per_day"] = int(
                record["rotated_bytes"] / span
            )

    directives = logrotate.get("effective") or {}
    rotate_raw = directives.get("rotate")
    keep = 0
    if rotate_raw:
        try:
            keep = max(0, int(rotate_raw))
        except ValueError:
            keep = 0
    ordered = sorted(rotated, key=lambda item: item["mtime"], reverse=True)
    excess = ordered[keep:]
    record["policy_keep"] = keep
    record["policy_excess_files"] = [item["path"] for item in excess]
    record["policy_excess_bytes"] = sum(item["allocated_bytes"] for item in excess)
    size_limit = None
    for key in ("maxsize", "size"):
        if key in directives:
            size_limit = _parse_size(directives[key])
            if size_limit is not None:
                record["estimate_basis"] = f"logrotate:{key}"
                break
    if size_limit is not None and record["current_allocated_bytes"] > size_limit:
        record["reclaimable_estimate_bytes"] = (
            record["current_allocated_bytes"] - size_limit
        )
        record["estimate_basis"] = f"logrotate:{key}"
    elif rotate_raw:
        record["reclaimable_estimate_bytes"] = record["policy_excess_bytes"]
        record["estimate_basis"] = "logrotate:rotate-excess"
    record["effective_policy"] = {
        "rotate": directives.get("rotate"),
        "maxsize": directives.get("maxsize"),
        "size": directives.get("size"),
        "frequency": next(
            (
                key
                for key in ("hourly", "daily", "weekly", "monthly", "yearly")
                if key in directives
            ),
            None,
        ),
        "compress": "compress" in directives,
    }
    record["journald"] = {
        "SystemMaxUse": journald.get("effective", {}).get("SystemMaxUse"),
        "MaxRetentionSec": journald.get("effective", {}).get("MaxRetentionSec"),
    }
    return record


def _journal_usage(root: Path, *, deadline: float, max_entries: int) -> dict:
    path = root / "var/log/journal"
    measurement = _measure_path(
        path,
        device=None,
        deadline=deadline,
        remaining_entries=max_entries,
    )
    record = _owner_record("journald", path, subset_of="var", measurement=measurement)
    record["allocated_bytes"] = measurement["allocated_bytes"]
    return record


def inspect_syslog_rotation(
    root: str | Path = "/",
    *,
    deadline_seconds: float = DEFAULT_DEADLINE_SECONDS,
    max_entries: int = DEFAULT_MAX_ENTRIES,
    now: datetime | None = None,
) -> dict:
    """Inspect syslog growth and the effective logrotate/journald policy."""

    root_path = Path(os.path.abspath(os.path.expanduser(str(root))))
    moment = _now(now)
    deadline = time.monotonic() + max(0.0, deadline_seconds)
    logrotate = inspect_logrotate(root_path)
    journald = inspect_journald(root_path)
    logs = [
        _log_record(
            root_path,
            relative,
            now=moment,
            logrotate=logrotate,
            journald=journald,
        )
        for relative in SYSLOG_CANDIDATES
    ]
    present = [log for log in logs if log["present"]]
    journal_usage = _journal_usage(
        root_path, deadline=deadline, max_entries=max(0, int(max_entries))
    )
    journal_cap = journald.get("sizes", {}).get("SystemMaxUse")
    journal_excess = None
    if journal_cap is not None:
        journal_excess = max(0, journal_usage["allocated_bytes"] - journal_cap)
    limitations = []
    limitations.extend(logrotate.get("limitations", []))
    limitations.extend(journald.get("limitations", []))
    if not present:
        limitations.append(
            "Nie znaleziono bieżących plików syslog/messages/kern.log/auth.log."
        )
    if logrotate.get("status") != STATUS_COMPLETE:
        limitations.append(
            f"Polityka logrotate: {logrotate.get('status')}; efektywne wartości mogą być niepełne."
        )
    if journald.get("status") != STATUS_COMPLETE:
        limitations.append(
            f"Polityka journald: {journald.get('status')}; limity mogą być niepełne."
        )
    return {
        "schema": SCHEMA_ROTATION,
        "observed_at": _iso(moment),
        "root": str(root_path),
        "logrotate": logrotate,
        "journald": journald,
        "journal_usage": journal_usage,
        "journal_reclaimable_estimate_bytes": journal_excess,
        "logs": logs,
        "limitations": limitations,
        "data_mutations": 0,
    }


def _size_or_none(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def plan_cleanup_candidates(
    attribution: dict,
    rotation: dict,
    *,
    min_unattributed_bytes: int = DEFAULT_UNATTRIBUTED_ALERT_BYTES,
) -> list[dict]:
    """Return exact, approval-gated cleanup candidates; never executes them."""

    candidates: list[dict] = []
    for log in rotation.get("logs", []):
        if not log.get("present"):
            continue
        excess_paths = list(log.get("policy_excess_files") or [])
        excess_bytes = int(log.get("policy_excess_bytes") or 0)
        if excess_paths and excess_bytes > 0:
            candidates.append(
                {
                    "id": f"logrotate-prune-{log['name']}",
                    "owner": "rsyslog/logrotate",
                    "kind": "log-prune",
                    "paths": excess_paths,
                    "attributed_bytes": excess_bytes,
                    "reclaimable_estimate_bytes": excess_bytes,
                    "estimate": True,
                    "effect": (
                        "Usuwa wyłącznie wygeneracje rotacji ponad efektywne "
                        f"`rotate {log.get('policy_keep')}`; bieżący plik pozostaje."
                    ),
                    "destructive": True,
                    "requires_service_change": False,
                    "requires_approval": True,
                    "preconditions": [
                        "Właściciel rsyslog zatwierdza usunięcie wskazanych plików.",
                        "Sprawdź, że wskazane pliki nadal są archiwalne, a nie w użyciu.",
                    ],
                    "executed": False,
                }
            )
        current_bytes = int(log.get("current_allocated_bytes") or 0)
        if current_bytes > 0:
            candidates.append(
                {
                    "id": f"log-truncate-{log['name']}",
                    "owner": "rsyslog",
                    "kind": "log-truncate",
                    "paths": [log["path"]],
                    "attributed_bytes": current_bytes,
                    "reclaimable_estimate_bytes": current_bytes,
                    "estimate": True,
                    "effect": (
                        "Opróżnia bieżący plik logu (np. przez rotację lub truncate); "
                        "traci treść nieprzeniesioną do archiwum i wymaga zgody "
                        "właściciela logów."
                    ),
                    "destructive": True,
                    "requires_service_change": True,
                    "requires_approval": True,
                    "preconditions": [
                        "Najpierw napraw efektywną politykę rotacji, aby plik nie odrósł.",
                        "Zatwierdź utratę bieżących wpisów logu.",
                    ],
                    "executed": False,
                }
            )

    journal = rotation.get("journal_usage", {})
    journal_bytes = int(journal.get("allocated_bytes") or 0)
    journal_excess = _size_or_none(rotation.get("journal_reclaimable_estimate_bytes"))
    if journal_bytes > 0 and (journal_excess is None or journal_excess > 0):
        candidates.append(
            {
                "id": "journald-vacuum",
                "owner": "systemd-journald",
                "kind": "journal-vacuum",
                "paths": [journal.get("path", "/var/log/journal")],
                "attributed_bytes": journal_bytes,
                "reclaimable_estimate_bytes": journal_excess,
                "estimate": True,
                "effect": (
                    "Przycina dziennik do efektywnego `SystemMaxUse`; bez "
                    "odczytanego limitu operator musi wskazać docelowy rozmiar."
                    if journal_excess is not None
                    else "Wymaga wskazania docelowego rozmiaru; limit journald nieczytelny."
                ),
                "destructive": True,
                "requires_service_change": True,
                "requires_approval": True,
                "preconditions": [
                    "Zatwierdź zakres retencji journald i docelowy rozmiar.",
                ],
                "executed": False,
            }
        )

    unattributed = _size_or_none(attribution.get("unattributed_bytes"))
    if unattributed is not None and unattributed >= min_unattributed_bytes:
        candidates.append(
            {
                "id": "root-unattributed-audit",
                "owner": "root",
                "kind": "read-only-audit",
                "paths": [attribution.get("root", "/")],
                "attributed_bytes": unattributed,
                "reclaimable_estimate_bytes": None,
                "estimate": True,
                "effect": (
                    "Odczyt uprzywilejowany (`du`, `docker system df`, mounty) dla "
                    "przestrzeni nieprzypisanej do zmierzonych właścicieli; bez zmian."
                ),
                "destructive": False,
                "requires_service_change": False,
                "requires_approval": True,
                "preconditions": [
                    "Operator zapewnia odczyt uprzywilejowany dla /var/lib/docker i mountów.",
                ],
                "executed": False,
            }
        )
    return candidates


def collect_root_attribution(
    root: str | Path = "/",
    *,
    deadline_seconds: float = DEFAULT_DEADLINE_SECONDS,
    max_entries: int = DEFAULT_MAX_ENTRIES,
    now: datetime | None = None,
    min_unattributed_bytes: int = DEFAULT_UNATTRIBUTED_ALERT_BYTES,
) -> dict:
    """Build the complete read-only attribution, rotation and cleanup plan."""

    attribution = attribute_root_usage(
        root,
        deadline_seconds=deadline_seconds,
        max_entries=max_entries,
        now=now,
    )
    rotation = inspect_syslog_rotation(
        root,
        deadline_seconds=deadline_seconds,
        max_entries=max_entries,
        now=now,
    )
    candidates = plan_cleanup_candidates(
        attribution, rotation, min_unattributed_bytes=min_unattributed_bytes
    )
    return {
        "schema": SCHEMA,
        "observed_at": attribution["observed_at"],
        "root": attribution["root"],
        "attribution": attribution,
        "rotation": rotation,
        "cleanup_candidates": candidates,
        "data_mutations": 0,
    }
