"""Bounded local diagnostics for host autonomy pipeline health."""

from __future__ import annotations

import contextlib
import json
import os
import platform
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

AUTONOMY_HEALTH_SCHEMA = "fixos.autonomy-health/v1"
DEFAULT_SWEEP_STALE_MINUTES = 180.0
DEFAULT_RESTART_LOOP_THRESHOLD = 10
RESTART_LOOP_REPORT_LIMIT = 10
AUTONOMY_UNIT_KEYWORDS: tuple[str, ...] = (
    "planfile",
    "autonom",
    "validator",
    "willman",
    "heyasa",
    "onedev",
    "subactor",
)


def _resolve_xdg_dir(
    override: str | Path | None,
    *,
    env_var: str,
    home_path: Path,
    explicit_home: bool,
    relative_parts: tuple[str, ...],
) -> Path:
    if override is not None:
        return Path(override).expanduser()
    if not explicit_home:
        env_value = (os.environ.get(env_var) or "").strip()
        if env_value:
            return Path(env_value).expanduser()
    return home_path.joinpath(*relative_parts)


def _parse_iso_datetime(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def _inspect_pr_sweep(state_home: Path, current_now: datetime) -> dict[str, Any]:
    """Read latest fleet PR sweep summary without network calls."""
    sweep_dir = state_home / "willman" / "fleet-pr-sweep"
    summary_path = sweep_dir / "latest-summary.json"
    result: dict[str, Any] = {
        "available": False,
        "source": None,
        "recorded_at": None,
        "age_minutes": None,
        "total": 0,
        "ready": 0,
        "failing": 0,
        "stale_ready_over_24h": [],
    }

    if summary_path.is_file():
        with contextlib.suppress(OSError, ValueError, TypeError, json.JSONDecodeError):
            payload = json.loads(summary_path.read_text(encoding="utf-8"))
            if isinstance(payload, dict) and (
                payload.get("schema") == "heyasa.fleet-pr-sweep/v1"
                or "total" in payload
                or "ready" in payload
            ):
                recorded_dt = _parse_iso_datetime(payload.get("recorded_at"))
                if recorded_dt is None:
                    recorded_dt = datetime.fromtimestamp(
                        summary_path.stat().st_mtime, tz=timezone.utc
                    )
                age_minutes = round(
                    max(0.0, (current_now - recorded_dt).total_seconds() / 60.0), 1
                )
                stale_raw = payload.get("stale_ready_over_24h")
                stale = (
                    [str(item) for item in stale_raw if item]
                    if isinstance(stale_raw, list)
                    else []
                )
                result.update(
                    {
                        "available": True,
                        "source": str(summary_path),
                        "recorded_at": recorded_dt.isoformat(),
                        "age_minutes": age_minutes,
                        "total": int(payload.get("total") or 0),
                        "ready": int(payload.get("ready") or 0),
                        "failing": int(payload.get("failing") or 0),
                        "stale_ready_over_24h": stale,
                    }
                )
                return result

    if not sweep_dir.is_dir():
        return result

    candidates = sorted(sweep_dir.glob("prs-*.json"), key=lambda item: item.name)
    for report_path in reversed(candidates):
        try:
            rows = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            continue
        if not isinstance(rows, list):
            continue
        recorded_dt = datetime.fromtimestamp(
            report_path.stat().st_mtime, tz=timezone.utc
        )
        age_minutes = round(
            max(0.0, (current_now - recorded_dt).total_seconds() / 60.0), 1
        )
        ready = sum(
            1 for row in rows if isinstance(row, dict) and row.get("class") == "READY"
        )
        failing = sum(
            1
            for row in rows
            if isinstance(row, dict)
            and str(row.get("class") or "").upper() in {"FAIL", "FAILING"}
        )
        result.update(
            {
                "available": True,
                "source": str(report_path),
                "recorded_at": recorded_dt.isoformat(),
                "age_minutes": age_minutes,
                "total": len(rows),
                "ready": ready,
                "failing": failing,
                "stale_ready_over_24h": [],
            }
        )
        return result

    return result


def _systemctl(
    *args: str, timeout: float
) -> tuple[str | None, str | None]:
    """Run one bounded systemctl query; return (stdout, error)."""
    try:
        proc = subprocess.run(
            ["systemctl", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None, "timeout"
    except OSError as exc:
        return None, str(exc)
    if proc.returncode != 0:
        return None, (proc.stderr or "").strip() or f"exit {proc.returncode}"
    return proc.stdout, None


def _parse_restart_loops(
    text: str, *, scope: str, min_restarts: int
) -> list[dict[str, Any]]:
    """Units systemd keeps relaunching: each attempt costs CPU and log volume."""
    loops: list[dict[str, Any]] = []
    for block in text.split("\n\n"):
        fields = dict(
            line.split("=", 1) for line in block.splitlines() if "=" in line
        )
        unit_name = fields.get("Id")
        if not unit_name:
            continue
        lowered = unit_name.lower()
        if not any(keyword in lowered for keyword in AUTONOMY_UNIT_KEYWORDS):
            continue
        try:
            restarts = int(fields.get("NRestarts", "0"))
        except ValueError:
            continue
        active = fields.get("ActiveState", "")
        substate = fields.get("SubState", "")
        looping = substate == "auto-restart" or active == "activating"
        if restarts < min_restarts or not looping:
            continue
        loops.append(
            {
                "unit": unit_name,
                "scope": scope,
                "restarts": restarts,
                "state": f"{active}/{substate}",
            }
        )
    return loops


def _inspect_systemd_units(
    *, timeout: float = 2.0, min_restarts: int = DEFAULT_RESTART_LOOP_THRESHOLD
) -> dict[str, Any]:
    """Query failed and restart-looping user/system units for host autonomy."""
    if platform.system() != "Linux" or not shutil.which("systemctl"):
        return {
            "available": False,
            "failed_units": [],
            "restart_loops": [],
            "error": None,
        }
    stdout, error = _systemctl(
        "--user", "list-units", "--state=failed", "--plain", "--no-legend",
        timeout=timeout,
    )
    if stdout is None:
        return {
            "available": False,
            "failed_units": [],
            "restart_loops": [],
            "error": error,
        }

    failed_units: list[str] = []
    for raw_line in stdout.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        unit_name = line.split()[0]
        lowered = unit_name.lower()
        if any(keyword in lowered for keyword in AUTONOMY_UNIT_KEYWORDS):
            failed_units.append(unit_name)

    restart_loops: list[dict[str, Any]] = []
    for scope, flag in (("user", "--user"), ("system", None)):
        command = (
            (flag, "show", "*.service", "--no-pager")
            if flag
            else ("show", "*.service", "--no-pager")
        )
        text, _scope_error = _systemctl(
            *command,
            "-p", "Id",
            "-p", "NRestarts",
            "-p", "ActiveState",
            "-p", "SubState",
            timeout=timeout,
        )
        if text is None:
            continue
        restart_loops.extend(
            _parse_restart_loops(text, scope=scope, min_restarts=min_restarts)
        )
    restart_loops.sort(key=lambda item: -int(item["restarts"]))
    return {
        "available": True,
        "failed_units": failed_units,
        "restart_loops": restart_loops[:RESTART_LOOP_REPORT_LIMIT],
        "error": None,
    }


def _read_load_per_cpu() -> tuple[float, int, float]:
    try:
        load_1 = float(os.getloadavg()[0])
    except (AttributeError, OSError, ValueError):
        load_1 = 0.0
    cpus = max(1, int(os.cpu_count() or 1))
    return round(load_1, 2), cpus, round(load_1 / cpus, 2)


def _inspect_host_budget(config_home: Path) -> dict[str, Any]:
    """Compare current host CPU load ratio against shared-host-budget thresholds."""
    load_1, cpus, load_per_cpu = _read_load_per_cpu()
    max_load_per_cpu: float | None = None
    budget_file: str | None = None

    subactor_dir = config_home / "subactor"
    if subactor_dir.is_dir():
        for path in sorted(subactor_dir.glob("shared-host-budget*.json")):
            with contextlib.suppress(OSError, ValueError, TypeError, json.JSONDecodeError):
                payload = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(payload, dict):
                    continue
                host_cfg = (payload.get("resource_admission") or {}).get("host")
                if not isinstance(host_cfg, dict):
                    continue
                if host_cfg.get("enabled") is False:
                    continue
                raw_max = host_cfg.get("max_load_per_cpu")
                if isinstance(raw_max, (int, float)) and raw_max > 0:
                    max_load_per_cpu = float(raw_max)
                    budget_file = str(path)
                    break

    admission_blocked = bool(
        max_load_per_cpu is not None and load_per_cpu > max_load_per_cpu
    )
    return {
        "configured": max_load_per_cpu is not None,
        "budget_file": budget_file,
        "load_1": load_1,
        "logical_cpus": cpus,
        "load_per_cpu": load_per_cpu,
        "max_load_per_cpu": max_load_per_cpu,
        "admission_blocked": admission_blocked,
    }


def collect_autonomy_health(
    *,
    home: str | Path | None = None,
    state_home: str | Path | None = None,
    config_home: str | Path | None = None,
    systemctl_timeout: float = 2.0,
    now: datetime | None = None,
    emit_urtlog: bool = True,
    urtlog_state_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Collect bounded local health telemetry for the host autonomy pipeline."""
    started = time.monotonic()
    current_now = now or datetime.now(timezone.utc)
    if current_now.tzinfo is None:
        current_now = current_now.replace(tzinfo=timezone.utc)

    explicit_home = home is not None
    home_path = Path(home).expanduser() if home is not None else Path.home()
    resolved_state_home = _resolve_xdg_dir(
        state_home,
        env_var="XDG_STATE_HOME",
        home_path=home_path,
        explicit_home=explicit_home,
        relative_parts=(".local", "state"),
    )
    resolved_config_home = _resolve_xdg_dir(
        config_home,
        env_var="XDG_CONFIG_HOME",
        home_path=home_path,
        explicit_home=explicit_home,
        relative_parts=(".config",),
    )

    pr_sweep = _inspect_pr_sweep(resolved_state_home, current_now)
    systemd = _inspect_systemd_units(timeout=systemctl_timeout)
    host_budget = _inspect_host_budget(resolved_config_home)

    alerts: list[dict[str, str]] = []
    recommendations: list[str] = []

    failed_units = systemd["failed_units"]
    if failed_units:
        sample_units = ", ".join(failed_units[:4])
        alerts.append(
            {
                "resource": "autonomy_systemd",
                "severity": "critical",
                "message": (
                    f"Awaria jednostek systemd autonomii ({len(failed_units)}): "
                    f"{sample_units}."
                ),
            }
        )
        recommendations.append(
            f"Sprawdź logi uszkodzonej jednostki: systemctl --user status {failed_units[0]}"
        )

    restart_loops = systemd.get("restart_loops") or []
    if restart_loops:
        sample_loops = ", ".join(
            f"{item['unit']} ({item['restarts']}x, {item['scope']})"
            for item in restart_loops[:4]
        )
        alerts.append(
            {
                "resource": "autonomy_restart_loop",
                "severity": "critical",
                "message": (
                    f"Pętle restartów jednostek autonomii ({len(restart_loops)}): "
                    f"{sample_loops}."
                ),
            }
        )
        recommendations.append(
            "Zdiagnozuj pętlę i zatrzymaj ją do naprawy: "
            f"systemctl --user status {restart_loops[0]['unit']}"
        )

    stale_prs = pr_sweep["stale_ready_over_24h"]
    if stale_prs:
        sample_prs = ", ".join(stale_prs[:3])
        alerts.append(
            {
                "resource": "autonomy_pr_sweep",
                "severity": "warning",
                "message": (
                    f"Gotowe PR oczekujące >24h ({len(stale_prs)}): {sample_prs} "
                    "(możliwe pominięcie >2d przez Validator lub brak wpisu w rejestrze)."
                ),
            }
        )
        recommendations.append(
            "Zweryfikuj PR >24h przez run-local-direct-pr.sh --preflight i rejestr Validatora."
        )

    age_minutes = pr_sweep.get("age_minutes")
    if (
        pr_sweep["available"]
        and isinstance(age_minutes, (int, float))
        and age_minutes > DEFAULT_SWEEP_STALE_MINUTES
    ):
        alerts.append(
            {
                "resource": "autonomy_pr_sweep_age",
                "severity": "warning",
                "message": (
                    f"Raport sweepu PR jest przestarzały ({age_minutes:.0f} min temu)."
                ),
            }
        )
        recommendations.append(
            "Sprawdź timer lub usługę odpowiedzialną za okresowy fleet PR sweep."
        )

    if host_budget["admission_blocked"]:
        alerts.append(
            {
                "resource": "autonomy_cpu_budget",
                "severity": "warning",
                "message": (
                    f"Obciążenie CPU ({host_budget['load_per_cpu']:.2f}/CPU) przekracza "
                    f"limit autonomii ({host_budget['max_load_per_cpu']:.2f}/CPU) — "
                    "ryzyko blokady cpu_load_exceeded."
                ),
            }
        )
        recommendations.append(
            "Zidentyfikuj procesy obciążające CPU przez: fixos anomalies --processes-only"
        )

    if any(alert["severity"] == "critical" for alert in alerts):
        status = "critical"
    elif alerts:
        status = "degraded"
    else:
        status = "ok"

    urtlog_emitted = False
    if emit_urtlog:
        from fixos.diagnostics.urtlog_emit import emit_urtlog_record

        urtlog_emitted = emit_urtlog_record(
            action="autonomy.health",
            uri="proc://semcod/fixos/autonomy-health/v1",
            status="failed" if status == "critical" else "succeeded",
            details={
                "target": "autonomy-pipeline",
                "status": status,
                "failed_units": failed_units,
                "restart_loop_units": [
                    item["unit"] for item in restart_loops[:5]
                ],
                "stale_ready_count": len(stale_prs),
                "admission_blocked": host_budget["admission_blocked"],
            },
            state_dir=urtlog_state_dir,
        )

    return {
        "schema": AUTONOMY_HEALTH_SCHEMA,
        "generated_at": current_now.isoformat(),
        "duration_ms": round((time.monotonic() - started) * 1000),
        "status": status,
        "pr_sweep": pr_sweep,
        "systemd": systemd,
        "host_budget": host_budget,
        "alerts": alerts,
        "recommendations": recommendations,
        "urtlog_emitted": urtlog_emitted,
    }
