"""Autonomy services diagnostic plugin — Planfile discovery 503 recovery."""

from __future__ import annotations

import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request

from fixos.plugins.base import DiagnosticPlugin, DiagnosticResult, Finding, Severity

DEFAULT_PLANFILE_PORT = 18769
_CONTAINER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


def default_planfile_discovery_url() -> str:
    """Build local Planfile discovery probe URL from env or default port."""
    base = os.environ.get("PLANFILE_URL") or os.environ.get("SUBACTOR_PLANFILE_URL")
    if base:
        clean = base.rstrip("/")
    else:
        raw_port = os.environ.get("PLANFILE_PORT", str(DEFAULT_PLANFILE_PORT)).strip()
        port = int(raw_port) if raw_port.isdigit() else DEFAULT_PLANFILE_PORT
        clean = f"http://127.0.0.1:{port}"
    return (
        f"{clean}/tickets/discovery"
        "?mode=queue&queue=coding-agent&state=pending&view=summary&limit=1"
    )


def _port_from_url(url: str) -> int:
    parsed = urllib.parse.urlparse(url)
    if parsed.port is not None:
        return parsed.port
    return 443 if parsed.scheme == "https" else 80


def probe_planfile_discovery(url: str, *, timeout: float = 2.0) -> tuple[int | None, str]:
    """Return ``(status_code, body_snippet)``, or ``(None, "")`` when unreachable."""
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read(4096).decode("utf-8", errors="replace")
            return resp.status, body
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read(4096).decode("utf-8", errors="replace")
        except Exception:
            body = ""
        return exc.code, body
    except (urllib.error.URLError, TimeoutError, OSError):
        return None, ""


def find_container_by_port(port: int, *, timeout: float = 5.0) -> str | None:
    """Resolve running Docker container publishing ``port`` safely by name."""
    try:
        proc = subprocess.run(
            ["docker", "ps", "--filter", f"publish={port}", "--format", "{{.Names}}"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    for line in (proc.stdout or "").splitlines():
        candidate = line.strip()
        if _CONTAINER_NAME_RE.fullmatch(candidate):
            return candidate
    return None


class Plugin(DiagnosticPlugin):
    """Detect local Planfile `/tickets/discovery` 503 (`ticket_index_stale`) stalls."""

    name = "autonomy"
    description = "Diagnostyka lokalnych usług autonomii (Planfile /tickets/discovery 503)"
    platforms = ["linux", "macos"]

    def diagnose(self) -> DiagnosticResult:
        findings: list[Finding] = []
        url = default_planfile_discovery_url()
        status_code, body = probe_planfile_discovery(url)
        raw_data: dict[str, object] = {
            "planfile_discovery_url": url,
            "planfile_status": status_code,
        }

        is_stale_503 = status_code == 503 or (
            status_code is not None and status_code >= 500 and "ticket_index_stale" in body
        )
        if is_stale_503:
            port = _port_from_url(url)
            container = find_container_by_port(port)
            raw_data["planfile_container"] = container
            stale_marker = "ticket_index_stale" if "ticket_index_stale" in body else f"HTTP {status_code}"
            command = f"docker restart --time 30 {container}" if container else None
            container_note = f" Kontener: {container}." if container else ""
            findings.append(
                Finding(
                    title=f"Planfile /tickets/discovery zwraca {status_code} ({stale_marker})",
                    severity=Severity.WARNING,
                    description=(
                        f"Lokalny endpoint {url} odpowiedział kodem {status_code} ({stale_marker})."
                        f"{container_note} Może to blokować pobranie kolejki autonomii."
                    ),
                    suggestion=(
                        f"Zrestartuj kontener z łagodnym zamknięciem: `{command}`."
                        if command
                        else "Zrestartuj lokalny kontener Planfile (`docker restart --time 30 <kontener>`)."
                    ),
                    command=command,
                    data={
                        "url": url,
                        "status_code": status_code,
                        "marker": stale_marker,
                        "container": container,
                    },
                )
            )

        status = Severity.OK
        if any(f.severity == Severity.CRITICAL for f in findings):
            status = Severity.CRITICAL
        elif any(f.severity == Severity.WARNING for f in findings):
            status = Severity.WARNING

        return DiagnosticResult(
            plugin_name=self.name,
            status=status,
            findings=findings,
            raw_data=raw_data,
        )
