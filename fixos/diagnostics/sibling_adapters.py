"""Optional read-only adapters for sibling semcod/fix* and uncrash packages.

None of the sibling libraries are required dependencies of ``fixos``.  When a
sibling package or CLI is installed it is discovered and reused cleanly; when
absent, callers get explicit availability metadata or safe read-only fallbacks.
"""

from __future__ import annotations

import importlib
import json
import os
import re
import shutil
import stat
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ADAPTER_SCHEMA = "fixos.sibling-adapters/v1"
UNCRASH_STORAGE_SCHEMA = "fixos.uncrash-storage/v1"
UNCRASH_PENDING_CLEANUP_SCHEMA = "fixos.uncrash-pending-cleanup/v1"
DEFAULT_UNCRASH_STALE_SECONDS = 86400
MAX_RECEIPT_BYTES = 1024 * 1024
_PENDING_SNAPSHOT_RE = re.compile(r"^\.pending-\d{8}T\d{12}-[a-f0-9]{12}$")


@dataclass(frozen=True)
class SiblingSpec:
    """Declarative metadata for one optional sibling tool or package."""

    name: str
    python_module: str
    cli_name: str
    capabilities: tuple[str, ...]
    purpose: str


SIBLING_SPECS: tuple[SiblingSpec, ...] = (
    SiblingSpec(
        name="fixmem",
        python_module="fixmem",
        cli_name="fixmem",
        capabilities=(
            "state_retention",
            "storage_rules",
            "memory_status",
            "storage_status",
        ),
        purpose="RAM/storage lifecycle inspection, storage rules, and state retention.",
    ),
    SiblingSpec(
        name="fixswap",
        python_module="fixswap",
        cli_name="fixswap",
        capabilities=(
            "memory_status_cli",
            "diagnostics_catalog",
            "policy_explanations",
        ),
        purpose="Adaptive swap controller and read-only memory/swap diagnostics.",
    ),
    SiblingSpec(
        name="fixop",
        python_module="fixop",
        cli_name="fixop",
        capabilities=("dns", "firewall", "containers", "systemd", "tls"),
        purpose="Infrastructure checks (DNS, firewall, containers, systemd, TLS).",
    ),
    SiblingSpec(
        name="fixgpu",
        python_module="fixgpu",
        cli_name="fixgpu",
        capabilities=("gpu_observation",),
        purpose="GPU device, VRAM, load, and temperature telemetry.",
    ),
    SiblingSpec(
        name="fixaccess",
        python_module="fixaccess",
        cli_name="fixaccess",
        capabilities=("access_rules",),
        purpose="Local Linux access permission remediation for fixos fix auto.",
    ),
    SiblingSpec(
        name="uncrash",
        python_module="uncrash",
        cli_name="uncrash",
        capabilities=(
            "pending_snapshot_audit",
            "locked_pending_prune",
            "retention_receipt",
        ),
        purpose="Snapshot backup diagnostics and locked cleanup of stale .pending-* staging dirs.",
    ),
)


def _import_optional(module_name: str) -> Any | None:
    try:
        return importlib.import_module(module_name)
    except Exception:  # noqa: BLE001 - optional sibling must never break fixos
        return None


def _module_version(module: Any) -> str | None:
    raw = getattr(module, "__version__", None)
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return None


def _extra_probe(spec: SiblingSpec, module: Any | None) -> dict[str, Any]:
    details: dict[str, Any] = {}
    if spec.name == "fixmem" and module is not None:
        api_info = getattr(module, "api_info", None)
        if callable(api_info):
            try:
                info = api_info()
                if isinstance(info, dict):
                    details["api_schema"] = info.get("schema")
                    details["api_version"] = info.get("apiVersion")
            except Exception:  # noqa: BLE001
                pass
    elif spec.name == "fixaccess" and module is not None:
        ids = getattr(module, "IDS", None)
        if isinstance(ids, (tuple, list)):
            details["rule_count"] = len(ids)
    elif spec.name == "fixgpu":
        from fixos.diagnostics.checks import gpu as gpu_check

        details["hook_active"] = gpu_check._observation is not None
    elif spec.name == "fixswap":
        details["diagnostics_available"] = _import_optional("fixswap.diagnostics") is not None
    elif spec.name == "uncrash":
        diag = _import_optional("uncrash.diagnostics")
        store = _import_optional("uncrash.store")
        details["pending_audit_available"] = callable(
            getattr(diag, "audit_pending_snapshots", None)
        )
        details["locked_prune_available"] = callable(getattr(store, "Store", None)) and callable(
            getattr(store, "no_links", None)
        )
    return details


def discover_sibling_adapters() -> dict[str, Any]:
    """Return read-only discovery metadata for optional sibling packages and CLIs."""
    rows: list[dict[str, Any]] = []
    for spec in SIBLING_SPECS:
        module = _import_optional(spec.python_module)
        cli_path = shutil.which(spec.cli_name)
        python_available = module is not None
        cli_available = cli_path is not None
        row: dict[str, Any] = {
            "name": spec.name,
            "python_module": spec.python_module,
            "python_available": python_available,
            "version": _module_version(module) if module is not None else None,
            "cli_name": spec.cli_name,
            "cli_available": cli_available,
            "cli_path": cli_path,
            "available": python_available or cli_available,
            "capabilities": list(spec.capabilities),
            "purpose": spec.purpose,
            "details": _extra_probe(spec, module),
        }
        rows.append(row)
    return {
        "schema": ADAPTER_SCHEMA,
        "adapters": rows,
        "available_count": sum(1 for row in rows if row["available"]),
        "total_count": len(rows),
    }


def read_fixmem_storage_status(path: Path | None = None) -> dict[str, Any] | None:
    """Delegate storage_status inspection to fixmem when installed."""
    fixmem = _import_optional("fixmem")
    fn = getattr(fixmem, "storage_status", None) if fixmem is not None else None
    if not callable(fn):
        return None
    try:
        result = fn(path) if path is not None else fn()
        return result if isinstance(result, dict) else None
    except Exception:  # noqa: BLE001
        return None


def read_fixmem_memory_status() -> dict[str, Any] | None:
    """Delegate memory_status inspection to fixmem when installed."""
    fixmem = _import_optional("fixmem")
    fn = getattr(fixmem, "memory_status", None) if fixmem is not None else None
    if not callable(fn):
        return None
    try:
        result = fn()
        return result if isinstance(result, dict) else None
    except Exception:  # noqa: BLE001
        return None


def fixmem_file_kind(path: Path, header: bytes = b"") -> str:
    """Classify a file using fixmem.storage_rules when installed, else local rules."""
    mod = _import_optional("fixmem.storage_rules")
    fn = getattr(mod, "file_kind", None) if mod is not None else None
    if callable(fn):
        try:
            kind = fn(path, header)
            if isinstance(kind, str):
                return kind
        except Exception:  # noqa: BLE001
            pass
    from fixos.diagnostics.storage_rules import file_kind as local_file_kind

    return local_file_kind(path, header)


def fixmem_decide_file(row: dict[str, Any]) -> dict[str, Any]:
    """Evaluate storage rules via fixmem when installed, else patched local fallback.

    Preserves ``open_by_process`` protection even when falling back to the
    older local ``fixos.diagnostics.storage_rules`` copy.
    """
    mod = _import_optional("fixmem.storage_rules")
    fn = getattr(mod, "decide_file", None) if mod is not None else None
    if callable(fn):
        try:
            decision = fn(row)
            if isinstance(decision, dict):
                return decision
        except Exception:  # noqa: BLE001
            pass
    from fixos.diagnostics.storage_rules import decide_file as local_decide_file

    effective = dict(row)
    if effective.get("open_by_process") and not effective.get("open_pids"):
        effective["open_pids"] = ["unknown-open-process"]
    return local_decide_file(effective)


def read_fixswap_status(
    *,
    timeout: float = 5.0,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> dict[str, Any] | None:
    """Run read-only ``fixswap status`` CLI when present on PATH."""
    cli = shutil.which("fixswap")
    if not cli:
        return None
    try:
        completed = runner(
            [cli, "status"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if completed.returncode != 0:
            return None
        payload = json.loads(completed.stdout)
        if isinstance(payload, dict) and payload.get("apply") is False:
            return payload
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return None


def _default_uncrash_state_root() -> Path:
    return Path.home() / ".local" / "state" / "uncrash"


def _read_uncrash_retention_receipt(state_root: Path) -> dict[str, Any] | None:
    receipt_path = state_root / "retention24h" / "last-cleanup.json"
    try:
        if receipt_path.is_symlink() or not receipt_path.is_file():
            return None
        info = os.lstat(receipt_path)
        if info.st_size > MAX_RECEIPT_BYTES:
            return None
        data = json.loads(receipt_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        return {
            "path": str(receipt_path),
            "schema": data.get("schema"),
            "observed_at": data.get("observedAt"),
            "retention_seconds": data.get("retentionSeconds"),
            "dry_run": data.get("dryRun"),
            "expired_count": data.get("expiredCount"),
            "skipped_unknown_count": len(data.get("skippedUnknown") or []),
            "free_bytes_before": data.get("freeBytesBefore"),
            "free_bytes_after": data.get("freeBytesAfter"),
        }
    except (OSError, ValueError, TypeError):
        return None


def _empty_pending_audit(stale_after_seconds: int) -> dict[str, Any]:
    return {
        "pending_count": 0,
        "stale_count": 0,
        "active_count": 0,
        "total_bytes": 0,
        "oldest_age_seconds": None,
        "stale_threshold_seconds": stale_after_seconds,
        "entries": [],
        "deleted": False,
    }


def _fallback_audit_pending_snapshots(
    snapshots_root: Path,
    *,
    now: datetime | None = None,
    stale_after_seconds: int = DEFAULT_UNCRASH_STALE_SECONDS,
    max_entries: int = 10000,
) -> dict[str, Any]:
    """Read-only fallback mirroring uncrash.diagnostics.audit_pending_snapshots."""
    now = now or datetime.now(timezone.utc)
    entries: list[dict[str, Any]] = []
    total_bytes = 0
    stale_count = 0
    active_count = 0
    oldest_age: float | None = None
    try:
        items = sorted(snapshots_root.iterdir(), key=lambda p: p.name)
    except OSError:
        return _empty_pending_audit(stale_after_seconds)
    for path in items:
        if not path.name.startswith(".pending-"):
            continue
        try:
            dstat = os.lstat(path)
        except OSError:
            continue
        if not stat.S_ISDIR(dstat.st_mode):
            continue
        mtime = datetime.fromtimestamp(dstat.st_mtime, tz=timezone.utc)
        age = max(0.0, (now - mtime).total_seconds())
        is_stale = age > stale_after_seconds
        if is_stale:
            stale_count += 1
        else:
            active_count += 1
        oldest_age = age if oldest_age is None else max(oldest_age, age)
        dir_bytes = 0
        scanned = 0
        truncated = False
        stack = [path]
        while stack and not truncated:
            current = stack.pop()
            try:
                with os.scandir(current) as it:
                    for item in it:
                        scanned += 1
                        if scanned > max_entries:
                            truncated = True
                            break
                        try:
                            st = item.stat(follow_symlinks=False)
                        except OSError:
                            continue
                        if stat.S_ISREG(st.st_mode):
                            dir_bytes += st.st_size
                        elif stat.S_ISDIR(st.st_mode):
                            stack.append(Path(item.path))
            except OSError:
                continue
        total_bytes += dir_bytes
        entries.append(
            {
                "id": path.name,
                "state": "stale" if is_stale else "active",
                "age_seconds": round(age, 1),
                "bytes": dir_bytes,
                "truncated": truncated,
            }
        )
    return {
        "pending_count": len(entries),
        "stale_count": stale_count,
        "active_count": active_count,
        "total_bytes": total_bytes,
        "oldest_age_seconds": round(oldest_age, 1) if oldest_age is not None else None,
        "stale_threshold_seconds": stale_after_seconds,
        "entries": entries,
        "deleted": False,
    }


def _validate_stale_seconds(stale_after_seconds: int) -> int:
    if isinstance(stale_after_seconds, bool) or not isinstance(stale_after_seconds, int):
        raise ValueError("stale_after_seconds must be a positive integer")
    if stale_after_seconds < 1:
        raise ValueError("stale_after_seconds must be at least 1")
    return stale_after_seconds


def inspect_uncrash_storage(
    state_root: Path | None = None,
    *,
    stale_after_seconds: int = DEFAULT_UNCRASH_STALE_SECONDS,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Read-only report on uncrash retention policy and .pending-* staging dirs.

    Reuses ``uncrash.diagnostics.audit_pending_snapshots`` when importable.
    Verified snapshots are always protected and never selected by this helper.
    """
    threshold = _validate_stale_seconds(stale_after_seconds)
    root = Path(state_root) if state_root is not None else _default_uncrash_state_root()
    snapshots_root = root / "snapshots"
    if snapshots_root.is_symlink() or not snapshots_root.is_dir():
        return {
            "schema": UNCRASH_STORAGE_SCHEMA,
            "present": False,
            "state_root": str(root),
            "snapshots_root": str(snapshots_root),
            "source": "none",
            "pending": _empty_pending_audit(threshold),
            "retention_receipt": _read_uncrash_retention_receipt(root),
            "verified_snapshots_protected": True,
            "deleted": False,
        }
    diag = _import_optional("uncrash.diagnostics")
    audit_fn = getattr(diag, "audit_pending_snapshots", None) if diag is not None else None
    source = "fallback"
    pending: dict[str, Any]
    if callable(audit_fn):
        try:
            candidate = audit_fn(
                snapshots_root,
                now=now,
                stale_after_seconds=threshold,
            )
            if isinstance(candidate, dict):
                pending = candidate
                source = "uncrash"
            else:
                pending = _fallback_audit_pending_snapshots(
                    snapshots_root, now=now, stale_after_seconds=threshold
                )
        except Exception:  # noqa: BLE001
            pending = _fallback_audit_pending_snapshots(
                snapshots_root, now=now, stale_after_seconds=threshold
            )
    else:
        pending = _fallback_audit_pending_snapshots(
            snapshots_root, now=now, stale_after_seconds=threshold
        )
    return {
        "schema": UNCRASH_STORAGE_SCHEMA,
        "present": True,
        "state_root": str(root),
        "snapshots_root": str(snapshots_root),
        "source": source,
        "pending": pending,
        "retention_receipt": _read_uncrash_retention_receipt(root),
        "verified_snapshots_protected": True,
        "deleted": False,
    }


def _safe_pending_id(entry_id: object) -> bool:
    if not isinstance(entry_id, str):
        return False
    return bool(_PENDING_SNAPSHOT_RE.fullmatch(entry_id))


def cleanup_uncrash_pending(
    state_root: Path | None = None,
    *,
    stale_after_seconds: int = DEFAULT_UNCRASH_STALE_SECONDS,
    dry_run: bool = False,
    selected_ids: Sequence[str] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Remove only stale ``.pending-*`` staging directories under uncrash's lock.

    Verified snapshots are never eligible.  If ``uncrash.store`` is not
    importable, deletion is refused rather than racing a live snapshot writer.
    """
    threshold = _validate_stale_seconds(stale_after_seconds)
    clock = now or datetime.now(timezone.utc)
    if clock.tzinfo is None:
        raise ValueError("now must include timezone info")
    report = inspect_uncrash_storage(
        state_root=state_root,
        stale_after_seconds=threshold,
        now=clock,
    )
    allowed_ids = set(selected_ids) if selected_ids is not None else None
    candidates = [
        entry
        for entry in (report["pending"].get("entries") or [])
        if entry.get("state") == "stale"
        and _safe_pending_id(entry.get("id"))
        and (allowed_ids is None or entry.get("id") in allowed_ids)
    ]
    base_result: dict[str, Any] = {
        "schema": UNCRASH_PENDING_CLEANUP_SCHEMA,
        "source": report["source"],
        "state_root": report["state_root"],
        "snapshots_root": report["snapshots_root"],
        "present": report["present"],
        "dry_run": bool(dry_run),
        "stale_threshold_seconds": threshold,
        "candidates": candidates,
        "removed": [],
        "removed_bytes": 0,
        "skipped": [],
        "errors": [],
        "skipped_reason": None,
        "retention_receipt": report["retention_receipt"],
        "verified_snapshots_protected": True,
    }
    if not report["present"]:
        base_result["skipped_reason"] = "store_missing"
        return base_result
    if dry_run or not candidates:
        return base_result

    store_mod = _import_optional("uncrash.store")
    store_cls = getattr(store_mod, "Store", None) if store_mod is not None else None
    no_links = getattr(store_mod, "no_links", None) if store_mod is not None else None
    sync_dir = getattr(store_mod, "sync_dir", None) if store_mod is not None else None
    if not callable(store_cls) or not callable(no_links):
        base_result["skipped_reason"] = "uncrash_unavailable"
        base_result["errors"].append(
            "uncrash.store unavailable; refusing unlocked deletion of .pending-* dirs"
        )
        return base_result

    root = no_links(Path(report["state_root"]))
    store = store_cls(root)
    removed: list[dict[str, Any]] = []
    skipped: list[str] = []
    errors: list[str] = []
    removed_bytes = 0
    free_before = shutil.disk_usage(root).free
    uid = os.getuid()

    with store.lock():
        snapshots_dir = no_links(store.snapshots)
        for entry in candidates:
            entry_id = entry["id"]
            target = snapshots_dir / entry_id
            if target.parent != snapshots_dir or not _safe_pending_id(target.name):
                skipped.append(entry_id)
                continue
            try:
                no_links(target)
                info = os.lstat(target)
                if not stat.S_ISDIR(info.st_mode) or info.st_uid != uid:
                    skipped.append(entry_id)
                    continue
                age = max(0.0, (clock - datetime.fromtimestamp(info.st_mtime, tz=timezone.utc)).total_seconds())
                if age <= threshold:
                    skipped.append(entry_id)
                    continue
                shutil.rmtree(target)
                removed.append(entry)
                removed_bytes += int(entry.get("bytes") or 0)
            except (OSError, ValueError) as exc:
                errors.append(f"{entry_id}: {exc}")
        if removed and callable(sync_dir):
            sync_dir(snapshots_dir)

    free_after = shutil.disk_usage(root).free
    base_result.update(
        {
            "removed": removed,
            "removed_bytes": removed_bytes,
            "skipped": skipped,
            "errors": errors,
            "free_bytes_before": free_before,
            "free_bytes_after": free_after,
        }
    )
    return base_result
