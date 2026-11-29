"""Fail-open canonical uritime.urtlog.record/v2 telemetry emitter for fixOS.

Persists events only when ``FIXOS_URTLOG_STATE_DIR`` or ``URTLOG_STATE_DIR`` (or an
explicit ``state_dir``) is configured. Uses ``urtlog.UrtLogStore`` when the optional
``urtlog`` package is importable, optionally relays via a configured loopback REST
API, and otherwise spools canonical v2-shaped JSONL into ``fixos-events.jsonl``
so ``UrtLogStore``'s transactional ``events.jsonl`` journal is never corrupted.
"""

from __future__ import annotations

import hashlib
import importlib
import ipaddress
import json
import os
import re
import socket
import sqlite3
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

URTLOG_RECORD_SCHEMA = "uritime.urtlog.record/v2"
FIXOS_ACTOR = "semcod:fixos"
_VALID_KINDS = frozenset({"log", "intent"})
_VALID_STATUSES = frozenset({"planned", "started", "succeeded", "failed", "unknown", "canceled"})
_VALID_STAGES = frozenset(
    {"commissioned", "input_bound", "started", "in_flight", "output_committed", "completed", "access_audit"}
)
_SLUG_RE = re.compile(r"[^a-z0-9._-]+")


def resolve_urtlog_state_dir(state_dir: str | Path | None = None) -> Path | None:
    """Return configured URTLog state directory, or ``None`` if disabled."""
    if state_dir is not None:
        raw = str(state_dir).strip()
        return Path(raw).expanduser() if raw else None
    raw_env = (
        os.environ.get("FIXOS_URTLOG_STATE_DIR")
        or os.environ.get("URTLOG_STATE_DIR")
        or ""
    ).strip()
    return Path(raw_env).expanduser() if raw_env else None


def _normalize_status(kind: str, raw_status: str) -> str:
    low = str(raw_status or "").strip().lower()
    if kind == "intent":
        return low if low in {"planned", "canceled"} else "planned"
    if low in _VALID_STATUSES:
        return low
    if low == "blocked":
        return "canceled"
    return "unknown"


def _normalize_stage(kind: str, status: str, raw_stage: str) -> str:
    low = str(raw_stage or "").strip().lower()
    if low in _VALID_STAGES:
        return low
    if kind == "intent":
        return "commissioned"
    return "started" if status == "started" else "completed"


def _slug(value: str, fallback: str = "fixos") -> str:
    cleaned = _SLUG_RE.sub("-", str(value or "").strip().lower()).strip("-")
    return cleaned or fallback


def _is_loopback_url(url: str) -> bool:
    parsed = urlsplit(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    host = parsed.hostname.strip().lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _post_dsl_loopback(dsl_line: str) -> bool:
    api_url = (os.environ.get("FIXOS_URTLOG_API_URL") or os.environ.get("URTLOG_API_URL") or "").strip()
    if not api_url or not _is_loopback_url(api_url):
        return False
    endpoint = api_url.rstrip("/") + "/v1/events/dsl"
    body = json.dumps({"dsl": dsl_line}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "X-Urtlog-Principal": FIXOS_ACTOR,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=2.0) as resp:  # nosec B310 - loopback enforced above
            return 200 <= resp.status < 300
    except (OSError, urllib.error.URLError, ValueError):
        return False


def emit_urtlog_record(
    *,
    action: str,
    uri: str,
    status: str = "succeeded",
    kind: str = "log",
    stage: str = "completed",
    details: dict[str, Any] | None = None,
    state_dir: str | Path | None = None,
) -> bool:
    """Persist one canonical ``uritime.urtlog.record/v2`` record fail-open."""
    target_dir = resolve_urtlog_state_dir(state_dir)
    if target_dir is None:
        return False

    canon_kind = kind if kind in _VALID_KINDS else "log"
    canon_status = _normalize_status(canon_kind, status)
    canon_stage = _normalize_stage(canon_kind, canon_status, stage)
    now = datetime.now(timezone.utc)
    at_us = int(now.timestamp()) * 1_000_000 + now.microsecond
    at_iso = now.isoformat().replace("+00:00", "Z")
    host = socket.gethostname()
    safe_uri = str(uri or "proc://semcod/fixos/event")
    target_val = str((details or {}).get("target") or (details or {}).get("mode") or action or "fixos")
    target_slug = _slug(target_val)[:48]
    event_digest = hashlib.sha256(f"{at_us}|{action}|{safe_uri}|{canon_status}|{target_val}".encode()).hexdigest()
    event_id = f"fixos-{event_digest[:16]}"
    in_urn = f"urn:uritime:fixos:target:{target_slug}"
    out_urn = f"urn:uritime:fixos:result:{event_id}"
    summary = f"{action}: {target_val} ({status})"
    meta: dict[str, Any] = {
        "action": action,
        "host": host,
        "original_status": str(status),
        "details": details or {},
    }

    try:
        urtlog_mod = importlib.import_module("urtlog")
    except (ImportError, OSError, AttributeError, RuntimeError):
        urtlog_mod = None

    if urtlog_mod is not None:
        try:
            try:
                op_uri = urtlog_mod.OperationUri.parse(safe_uri)
            except ValueError:
                op_uri = urtlog_mod.OperationUri.parse("proc://semcod/fixos/event")
            record = urtlog_mod.UrtEventRecord(
                event_id=event_id,
                kind=canon_kind,
                source="fixos",
                urt=urtlog_mod.UrtTime(at_us=at_us),
                uri=op_uri,
                inputs=(urtlog_mod.DataRef(urn=in_urn, role="target"),),
                outputs=(urtlog_mod.DataRef(urn=out_urn, role="result"),),
                status=canon_status,
                repository="semcod/fixos",
                actor=FIXOS_ACTOR,
                sensitivity="internal",
                owner_principal=FIXOS_ACTOR,
                run_id=event_id,
                stage=canon_stage,
                log_type="warning" if str(status).lower() in {"blocked", "failed"} else "audit",
                summary=summary,
                metadata=meta,
                custody=urtlog_mod.Custody(
                    commissioned_by=FIXOS_ACTOR,
                    executed_by=FIXOS_ACTOR,
                    recipients=("group:ops", "heyasa"),
                ),
            )
            with urtlog_mod.UrtLogStore(target_dir) as store:
                store.append(record)
            return True
        except (OSError, sqlite3.Error, RuntimeError, ValueError, TypeError, AttributeError, KeyError):
            return False

    dsl_prefix = "PLAN" if canon_kind == "intent" else "LOG"
    dsl_line = (
        f"{dsl_prefix} URT(at={at_iso}) URI({safe_uri}) "
        f"URN_IN({in_urn}) URN_OUT({out_urn}) STATUS({canon_status})"
    )
    if _post_dsl_loopback(dsl_line):
        return True

    fallback_record: dict[str, Any] = {
        "schema": URTLOG_RECORD_SCHEMA,
        "event_id": event_id,
        "kind": canon_kind,
        "source": "fixos",
        "urt": {"kind": "instant", "at": at_iso, "at_us": at_us, "tzid": "UTC"},
        "uri": {"raw": safe_uri},
        "inputs": [{"urn": in_urn, "role": "target", "sensitivity": "internal", "planned": canon_kind == "intent"}],
        "outputs": [{"urn": out_urn, "role": "result", "sensitivity": "internal", "planned": canon_kind == "intent"}],
        "status": canon_status,
        "stage": canon_stage,
        "repository": "semcod/fixos",
        "actor": FIXOS_ACTOR,
        "owner_principal": FIXOS_ACTOR,
        "summary": summary,
        "metadata": meta,
        "dsl": dsl_line,
    }
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        # Never append unindexed records into events.jsonl; keep UrtLogStore journal intact.
        spool_path = target_dir / "fixos-events.jsonl"
        with spool_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(fallback_record, ensure_ascii=False) + "\n")
        return True
    except OSError:
        return False


def emit_cleanup_veto(
    *,
    target: str,
    verdict: str,
    veto_codes: tuple[str, ...] | list[str],
    reasons: tuple[str, ...] | list[str],
    state_dir: str | Path | None = None,
) -> bool:
    """Emit a structured URTLog event when a hard cleanup veto protects a workspace."""
    return emit_urtlog_record(
        action="fixos.cleanup_veto",
        uri="proc://semcod/fixos/project-scanner/veto/v1",
        status="blocked",
        details={
            "target": target,
            "verdict": verdict,
            "veto_codes": list(veto_codes),
            "reasons": list(reasons),
        },
        state_dir=state_dir,
    )


def emit_cleanup_summary(
    *,
    mode: str,
    reclaimed_bytes: int,
    steps: list[str],
    dry_run: bool = False,
    errors: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
    state_dir: str | Path | None = None,
) -> bool:
    """Emit a structured URTLog event summarizing a fixOS cleanup run."""
    details_payload = {
        **(metadata or {}),
        "mode": mode,
        "reclaimed_bytes": int(reclaimed_bytes),
        "steps": list(steps),
        "dry_run": bool(dry_run),
        "errors": list(errors or []),
    }
    return emit_urtlog_record(
        action="fixos.cleanup_summary",
        uri="proc://semcod/fixos/cleanup/v1",
        status="failed" if errors else "succeeded",
        details=details_payload,
        state_dir=state_dir,
    )
