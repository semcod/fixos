"""`fixos anomalies`: report host anomalies, remove only selected stale data."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import click

from fixos.cli._cleanup_utils import _format_bytes
from fixos.diagnostics.host_anomalies import (
    GIB,
    SCHEMA,
    remove_paths,
    scan_all,
    scan_processes,
)
from fixos.diagnostics.process_states import summarize_process_states

_ORDER = {"high": 0, "medium": 1, "review": 2, "safe": 3, "low": 4, "protected": 5}


@click.command("anomalies")
@click.option("--json", "json_output", is_flag=True, help="Wynik maszynowy JSON.")
@click.option(
    "--processes-only",
    is_flag=True,
    help="Sprawdź procesy bez skanowania dysku i bez opcji usuwania.",
)
@click.option(
    "--min-size-gb",
    type=click.FloatRange(min=0.01),
    default=1.0,
    show_default=True,
    help="Minimalny rozmiar katalogu stanu lub indeksu IDE.",
)
@click.option(
    "--min-age-days",
    type=click.IntRange(min=1),
    default=14,
    show_default=True,
    help="Katalog stanu jest kandydatem, gdy nic w nim nie zmieniono tyle dni.",
)
@click.option(
    "--remove",
    "remove",
    multiple=True,
    type=click.Path(path_type=Path),
    help="Usuń wskazany katalog; tylko jeśli bieżący skan oznacza go jako usuwalny.",
)
@click.option(
    "--remove-safe",
    is_flag=True,
    help="Usuń wszystkie pozycje 'safe' (indeksy IDE, gdy IDE nie działa).",
)
@click.option("--dry-run", is_flag=True, help="Pokaż, co zostałoby usunięte.")
@click.option(
    "--budget-seconds",
    type=click.FloatRange(min=1.0),
    default=180.0,
    show_default=True,
    help="Budżet czasu na pełny skan; po nim raport jest częściowy.",
)
def anomalies(
    json_output,
    processes_only,
    min_size_gb,
    min_age_days,
    remove,
    remove_safe,
    dry_run,
    budget_seconds,
):
    """Wykrywa anomalie hosta, których nie widzi zwykłe czyszczenie cache.

    \b
    Sprawdza: usługi systemd w pętli restartów, logi kontenerów bez rotacji,
    duże nieużywane katalogi w ~/.local/state i ~/.local/share, indeksy IDE
    oraz procesy zombie i grupy osieroconych procesów.

    \b
    Przykłady:
      fixos anomalies                       # raport
      fixos anomalies --json                # raport maszynowy
      fixos anomalies --processes-only --json  # procesy dla HostGuard
      fixos anomalies --remove-safe         # usuń indeksy niedziałających IDE
      fixos anomalies --remove ~/.local/state/x/backups --dry-run
    """
    if processes_only:
        if remove or remove_safe:
            raise click.UsageError("--processes-only nie obsługuje opcji usuwania.")
        report = {
            "schema": SCHEMA,
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "scan_scope": "processes",
            "findings": scan_processes(),
            "process_states": summarize_process_states(),
            "reclaimable_bytes": 0,
        }
    else:

        def _progress(phase: str) -> None:
            if sys.stderr.isatty() and not json_output:
                click.echo(f"  skan: {phase}...", err=True)

        report = scan_all(
            min_bytes=int(min_size_gb * GIB),
            min_age_days=min_age_days,
            budget_seconds=budget_seconds,
            progress=_progress,
        )
    scan = report.get("scan") or {}
    if scan.get("complete") is False:
        skipped = scan.get("skipped") or []
        click.echo(
            "Uwaga: skan niepełny (budżet "
            f"{scan.get('budget_seconds', budget_seconds):.0f} s); pominięto: "
            + (", ".join(skipped) if skipped else "dalsze pomiary"),
            err=True,
        )
    findings = report["findings"]
    targets = [path.expanduser() for path in remove]
    if remove_safe:
        targets += [
            Path(f["subject"])
            for f in findings
            if f["removable"] and f["severity"] == "safe"
        ]
    if targets:
        if dry_run:
            report["would_remove"] = [
                str(path)
                for path in targets
                if any(f["removable"] and f["subject"] == str(path) for f in findings)
            ]
        else:
            report["removal"] = remove_paths(
                targets,
                findings,
                receipt_dir=Path.home() / ".local/state/fixos/receipts",
            )
    if json_output:
        click.echo(json.dumps(report, ensure_ascii=False, indent=2))
        return
    if not findings:
        click.echo("Nie wykryto anomalii.")
    for item in sorted(findings, key=lambda f: _ORDER.get(f["severity"], 9)):
        click.echo(f"[{item['severity']}] {item['category']}: {item['subject']}")
        click.echo(f"    {item['detail']}")
        for command in item["suggested_commands"]:
            click.echo(f"    $ {command}")
    states = report.get("process_states")
    if states and (states["uninterruptible_d_count"] or states["zombie_count"]):
        click.echo(
            f"\nStany procesów: {states['uninterruptible_d_count']} w oczekiwaniu "
            f"nieprzerywalnym (D), {states['zombie_count']} zombie (Z), "
            f"razem {states['total_tasks']}."
        )
        for group in states["uninterruptible_groups"]:
            click.echo(f"    D {group['count']}x {group['comm']} @ {group['wchan']}")
    click.echo(
        f"\nDo odzyskania po przeglądzie: {_format_bytes(report['reclaimable_bytes'])}"
    )
    for path in report.get("would_remove", []):
        click.echo(f"[DRY-RUN] rm -rf {path}")
    removal = report.get("removal")
    if removal:
        for item in removal["removed"]:
            click.echo(f"usunięto: {item['path']}")
        for item in removal["partial"]:
            click.echo(
                f"częściowo: {item['path']} (pozostało "
                f"{_format_bytes(item['remaining_bytes'])}, {item['reason']})"
            )
        for item in removal["refused"]:
            click.echo(f"pominięto: {item['path']} ({item['reason']})")
        click.echo(f"Zwolniono: {_format_bytes(removal['freed_bytes'])}")
