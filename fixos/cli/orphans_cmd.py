"""`fixos orphans`: report leaked desktop-session trees, stop them on request."""

from __future__ import annotations

import json
import time

import click

from fixos.diagnostics.orphaned_sessions import (
    DEFAULT_MIN_AGE_SECONDS,
    SCHEMA,
    scan_orphaned_sessions,
    stop_orphaned_sessions,
)

_ORDER = {"safe": 0, "protected": 1}
_SAMPLES = 5


def _safe_sessions(findings: list[dict]):
    for finding in findings:
        if finding["severity"] == "safe":
            yield from finding["evidence"]["sessions"]


def _would_stop(findings: list[dict]) -> list[dict]:
    return [
        {
            "pid": session["pid"],
            "display": session["display"],
            "comm": session["comm"],
            "signals_pids": session["pids"],
        }
        for session in _safe_sessions(findings)
    ]


def _echo_text(report: dict) -> None:
    findings = report["findings"]
    if not findings:
        click.echo("Nie wykryto sesji pulpitu z serwerem X.")
    for item in sorted(findings, key=lambda f: _ORDER.get(f["severity"], 9)):
        click.echo(f"[{item['severity']}] {item['category']}: {item['subject']}")
        click.echo(f"    {item['detail']}")
        if item["severity"] == "safe":
            sessions = item["evidence"]["sessions"]
            for session in sessions[:_SAMPLES]:
                click.echo(
                    f"    pid {session['pid']}  display {session['display'] or '-'}  "
                    f"{session['comm']}"
                )
            if len(sessions) > _SAMPLES:
                click.echo(f"    ... i {len(sessions) - _SAMPLES} więcej")
        else:
            for pid in item["evidence"].get("sample_pids", []):
                click.echo(f"    pid {pid}")
        for command in item["suggested_commands"]:
            click.echo(f"    $ {command}")
    if "would_stop" in report:
        if not report["would_stop"]:
            click.echo("Nie ma czego zatrzymywać: brak sesji oznaczonych jako bezpieczne.")
        for item in report["would_stop"]:
            tree = " ".join(str(pid) for pid in item["signals_pids"][:6])
            click.echo(
                f"[DRY-RUN] SIGTERM pid {item['pid']} (display {item['display'] or '-'}), "
                f"drzewo: {tree}"
            )
    stop = report.get("stop")
    if stop:
        for item in stop["stopped"]:
            click.echo(
                f"zatrzymano: pid {item['pid']} (display {item['display'] or '-'}, "
                f"{item['comm']}, sygnały {item['signals']}, {item['processes']} procesów)"
            )
        for item in stop["survived"]:
            click.echo(
                f"przetrwało nawet po SIGKILL: pid {item['pid']} "
                f"(display {item['display'] or '-'}, {item['comm']})"
            )
        for item in stop["refused"]:
            click.echo(f"pominięto: pid {item['pid']} ({item['reason']})")
        if stop.get("receipt"):
            click.echo(f"potwierdzenie: {stop['receipt']}")


@click.command("orphans")
@click.option("--json", "json_output", is_flag=True, help="Wynik maszynowy JSON.")
@click.option(
    "--min-age-minutes",
    type=click.IntRange(min=1),
    default=DEFAULT_MIN_AGE_SECONDS // 60,
    show_default=True,
    help="Sesja jest kandydatem dopiero po tylu minutach.",
)
@click.option(
    "--stop",
    "stop_sessions",
    is_flag=True,
    help="Zatrzymaj sesje oznaczone jako bezpieczne: ten sam użytkownik, bez klienta.",
)
@click.option(
    "--dry-run", is_flag=True, help="Pokaż, co zostałoby zatrzymane; nie wysyłaj sygnałów."
)
def orphans(json_output, min_age_minutes, stop_sessions, dry_run):
    """Wykrywa osierocone sesje pulpitu: drzewa z serwerem X, których twórca już nie istnieje.

    \b
    Przykłady:
      fixos orphans                     # raport
      fixos orphans --json              # raport maszynowy
      fixos orphans --stop --dry-run    # lista sygnałów bez wykonania
      fixos orphans --stop              # SIGTERM, po 5 s SIGKILL; potwierdzenie w receipts
    """

    report = {
        "schema": SCHEMA,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "min_age_seconds": min_age_minutes * 60,
        "findings": scan_orphaned_sessions(min_age_seconds=min_age_minutes * 60),
    }
    if stop_sessions:
        if dry_run:
            report["would_stop"] = _would_stop(report["findings"])
        else:
            report["stop"] = stop_orphaned_sessions(report["findings"])
    if json_output:
        click.echo(json.dumps(report, ensure_ascii=False, indent=2))
        return
    _echo_text(report)
