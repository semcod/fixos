"""Fail-open loopback UriBus emission for fixos resource alerts.

fixos answers "what is under pressure on this host". The bus is how oqllm and
the rest of the fleet read that answer, so every watch iteration publishes one
bounded evaluation through ``proc://uribus/eval/record``.

Enabled when ``FIXOS_URIBUS_URL`` / ``URIBUS_URL`` / ``URTLOG_API_URL`` names a
loopback bus, or when ``FIXOS_EMIT_URIBUS=1``. Disabled otherwise, so unit
tests never write to a live bus.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import platform
import re
from typing import Any, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

DEFAULT_URIBUS_URL = "http://127.0.0.1:18799"
DEFAULT_TIMEOUT_SECONDS = 1.5
_TRUTHY = frozenset({"1", "true", "yes", "on"})
# Most dangerous first: the reason code names the worst resource the host shows.
RESOURCE_ORDER = ("commit", "swap", "pressure", "memory", "disk", "cpu")


def resolve_uribus_url(
    explicit_url: str | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> str | None:
    env = os.environ if environ is None else environ
    raw = (
        str(explicit_url or "").strip()
        or str(env.get("FIXOS_URIBUS_URL") or "").strip()
        or str(env.get("URIBUS_URL") or "").strip()
        or str(env.get("URTLOG_API_URL") or "").strip()
    )
    if raw:
        return raw.rstrip("/")
    if str(env.get("FIXOS_EMIT_URIBUS") or "").strip().lower() in _TRUTHY:
        return DEFAULT_URIBUS_URL
    return None


def _validate_loopback_url(url: str) -> str:
    parsed = urlsplit(url.strip())
    host = (parsed.hostname or "").strip().lower()
    if parsed.scheme not in {"http", "https"} or not host:
        raise ValueError("REMOTE_LOOPBACK_REFUSED")
    if host != "localhost":
        try:
            if not ipaddress.ip_address(host).is_loopback:
                raise ValueError("REMOTE_LOOPBACK_REFUSED")
        except ValueError as exc:
            raise ValueError("REMOTE_LOOPBACK_REFUSED") from exc
    return url.rstrip("/")


def _host_slug() -> str:
    slug = re.sub(r"[^a-z0-9._-]+", "-", platform.node().strip().lower()).strip("-")
    return slug or "host"


def build_snapshot_eval_arguments(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    """Map one quick snapshot into `proc://uribus/eval/record` arguments."""
    alerts = [a for a in (snapshot.get("alerts") or []) if isinstance(a, Mapping)]
    critical = [a for a in alerts if a.get("severity") == "critical"]
    resources = {str(a.get("resource") or "") for a in alerts}
    worst = next((name for name in RESOURCE_ORDER if name in resources), "none")
    severity = "CRITICAL" if critical else ("WARNING" if alerts else "CLEAN")
    reason_code = f"FIXOS_{worst.upper()}_{severity}" if alerts else "FIXOS_CLEAN"
    basis = json.dumps(
        {
            "generated_at": str(snapshot.get("generated_at") or ""),
            "alerts": sorted((a.get("resource"), a.get("severity")) for a in alerts),
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    digest = hashlib.sha256(basis).hexdigest()[:16]
    args: dict[str, Any] = {
        "subject_event_id": f"fixos-quick-{digest}",
        "target_urn": f"urn:fixos:host:{_host_slug()}",
        "outcome": "failed" if critical else "succeeded",
        "executor": "service:fixos",
        "duration_ms": float(snapshot.get("duration_ms") or 0.0),
        "progress_delta": 0,
        "state_clean": not critical,
        "reason_code": reason_code,
        "detail": (
            f"alerts={len(alerts)} critical={len(critical)} resources={','.join(sorted(resources)) or 'none'}"
        )[:300],
    }
    if critical:
        args["failure_class"] = "transient_infra"
    return args


def emit_snapshot_to_uribus(
    snapshot: Mapping[str, Any],
    *,
    uribus_url: str | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    environ: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Best-effort fail-open emission. Never raises into the watch loop."""
    resolved = resolve_uribus_url(uribus_url, environ=environ)
    if resolved is None:
        return {"enabled": False, "sent": False}
    try:
        base_url = _validate_loopback_url(resolved)
    except ValueError:
        return {"enabled": True, "sent": False, "error_code": "REMOTE_LOOPBACK_REFUSED"}
    arguments = build_snapshot_eval_arguments(snapshot)
    payload = {
        "uri": "proc://uribus/eval/record",
        "arguments": arguments,
        "tenant": "default",
        "idempotency_key": f"fixos:{arguments['subject_event_id']}",
    }
    request = Request(
        f"{base_url}/v1/uribus/call",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-Urtlog-Principal": "service:fixos",
            "X-Urtlog-Roles": "node,ops",
            "X-Urtlog-Clearance": "internal",
        },
        method="POST",
    )
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(request, timeout=max(0.2, float(timeout_seconds))) as response:
            body = json.loads(response.read(65536).decode("utf-8") or "{}")
        return {
            "enabled": True,
            "sent": True,
            "reason_code": arguments["reason_code"],
            "plan_event_id": body.get("plan_event_id") if isinstance(body, Mapping) else None,
        }
    except HTTPError as exc:
        return {"enabled": True, "sent": False, "error_code": f"HTTP_{exc.code}"}
    except (URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError):
        return {"enabled": True, "sent": False, "error_code": "URIBUS_UNREACHABLE"}
