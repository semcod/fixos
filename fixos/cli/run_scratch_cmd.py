"""Remove test leftovers of finished `wellman run` invocations."""

from __future__ import annotations

import json
from pathlib import Path

import click

from fixos.diagnostics.run_scratch import remove_runs, scan_runs

_REASONS = {
    "other-name": "inna nazwa niż pozostałość po testach",
    "in-use": "używane przez działający proces",
    "not-ours-or-unreadable": "inny właściciel, inny dysk lub błąd odczytu",
}


def _printable(path: str) -> str:
    return path if path.isprintable() else ascii(path)


@click.command("run-scratch")
@click.argument("path", required=False, type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--days", default=7, type=click.IntRange(min=1), show_default=True, help="Najmniejszy wiek zakończonego przebiegu.")
@click.option("--limit", default=20, type=click.IntRange(1, 10000), show_default=True, help="Liczba pokazanych pozycji.")
@click.option("--apply", "apply_changes", is_flag=True, help="Usuń pozycje z listy. Bez tej opcji polecenie tylko pokazuje.")
@click.option("--yes", is_flag=True, help="Nie pytaj o potwierdzenie przy --apply.")
@click.option("--json", "json_output", is_flag=True, help="Lista jako JSON; niczego nie usuwa.")
def run_scratch(path, days, limit, apply_changes, yes, json_output):
    """Pokaż lub usuń pozostałości po testach z zakończonych przebiegów `wellman run`.

    Domyślnie przegląda ~/github. Opisy przebiegów (context.json) zostają.
    """
    if json_output and apply_changes:
        raise click.UsageError("--json tylko pokazuje listę; uruchom --apply osobno.")
    if yes and not apply_changes:
        raise click.UsageError("--yes działa tylko z --apply.")
    try:
        report = scan_runs(path or Path.home() / "github", days)
    except (OSError, ValueError) as error:
        raise click.ClickException(str(error)) from error
    if json_output:
        click.echo(json.dumps(report, ensure_ascii=True, indent=2))
        return
    items, kept = report["items"], report["kept"]
    click.echo(
        f"Przebiegi: {report['runs']}. Do usunięcia: {len(items)} katalogów, "
        f"{report['bytes'] / 10**9:.1f} GB (przebiegi starsze niż {days} dni)."
    )
    for item in items[:limit]:
        click.echo(f"{item['bytes'] / 10**9:9.2f} GB  {_printable(item['path'])}")
    if len(items) > limit:
        click.echo(f"… i {len(items) - limit} mniejszych (--limit).")
    if kept:
        click.echo(f"Zostaje {len(kept)} innych pozycji:")
        for item in kept[:limit]:
            click.echo(f"  {_printable(item['path'])}: {_REASONS[item['reason']]}")
    if not apply_changes:
        click.echo("Niczego nie usunięto. Aby usunąć, dodaj --apply.")
        return
    if not items or not (yes or click.confirm(f"Usunąć {len(items)} katalogów?", default=False)):
        click.echo("Niczego nie usunięto.")
        return
    removed, freed, failed = 0, 0, []
    for item, error in remove_runs(report):
        if error:
            failed.append((item, error))
        else:
            removed += 1
            freed += item["bytes"]
    click.echo(f"Usunięto {removed} katalogów, {freed / 10**9:.1f} GB.")
    for item, error in failed[:limit]:
        click.echo(f"  Zostało {_printable(item['path'])}: {error}")
    if failed:
        raise click.ClickException(f"Nie usunięto {len(failed)} katalogów.")
