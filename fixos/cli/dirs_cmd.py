"""Show which directories fill the disk. Read-only."""

from __future__ import annotations

import json
import math
from pathlib import Path

import click

from fixos.diagnostics.directory_usage import measure_directories

_STATUS = {
    "timed-out": "zmierzono część, zabrakło czasu",
    "not-measured": "nie zmierzono, zabrakło czasu",
    "unreadable-parts": "część bez prawa odczytu",
}
_SHOWN_INCOMPLETE = 20


def _printable(path: str) -> str:
    return path if path.isprintable() else ascii(path)


def render(report: dict, limit: int) -> str:
    gb = 10**9
    lines = [
        f"Zmierzono {report['measured_bytes'] / gb:.1f} GB w {_printable(report['root'])}; "
        f"na dysku zajęte {report['filesystem_used_bytes'] / gb:.1f} GB, "
        f"wolne {report['filesystem_free_bytes'] / gb:.1f} GB.",
        "",
    ]
    for item in report["directories"][:limit]:
        sign = "≥" if item["at_least"] else " "
        lines.append(f"{sign}{item['allocated_bytes'] / gb:8.1f} GB  {_printable(item['path'])}")
    hidden = len(report["directories"]) - limit
    if hidden > 0:
        lines.append(f"… i {hidden} mniejszych (--limit).")
    if report["incomplete"]:
        lines += ["", f"Niepełny pomiar: {len(report['incomplete'])} katalogów (zwiększ --max-seconds)."]
        for item in report["incomplete"][:_SHOWN_INCOMPLETE]:
            lines.append(f"  {_printable(item['path'])}: {_STATUS[item['status']]}")
    lines += [
        "",
        "Katalog nadrzędny pominięto, gdy 80% jego rozmiaru jest w jednym podkatalogu.",
        "Rozmiar nie dowodzi, że dane są zbędne. Polecenie niczego nie usuwa.",
    ]
    return "\n".join(lines)


@click.command("dirs")
@click.argument("path", required=False, type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--depth", default=4, type=click.IntRange(2, 12), show_default=True, help="Głębokość mapy.")
@click.option("--min-gb", default=1.0, type=click.FloatRange(min=0), show_default=True, help="Najmniejszy pokazany katalog, GB=10^9 B.")
@click.option("--limit", default=50, type=click.IntRange(1, 10000), show_default=True)
@click.option("--max-seconds", default=120.0, type=click.FloatRange(min=1, max=7200), show_default=True)
@click.option("--workers", default=4, type=click.IntRange(1, 16), show_default=True, help="Równoległe pomiary.")
@click.option("--json", "json_output", is_flag=True, help="Wyjście JSON.")
def dirs(path, depth, min_gb, limit, max_seconds, workers, json_output):
    """Pokaż katalogi, które zajmują najwięcej miejsca, także te z małymi plikami.

    Domyślnie mierzy HOME na jednym systemie plików. Tylko odczyt.
    """
    if not math.isfinite(min_gb) or not math.isfinite(max_seconds):
        raise click.UsageError("Próg i czas muszą być liczbami skończonymi.")
    try:
        report = measure_directories(
            path or Path.home(),
            depth=depth,
            min_bytes=int(min_gb * 10**9),
            max_seconds=max_seconds,
            workers=workers,
        )
    except OSError as error:
        raise click.ClickException(str(error)) from error
    if json_output:
        click.echo(json.dumps(report, ensure_ascii=True, indent=2))
    else:
        click.echo(render(report, limit))
