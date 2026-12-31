"""Show and run URI flows: measure, find the cause, plan, apply, verify."""

from __future__ import annotations

import json
import time
from collections.abc import Mapping

import click
import yaml

from fixos.uriflow import FlowError, FlowStep, builtin_flows, load_flow, run_flow

_GB = 10**9
_LEVELS = {"ok": "w normie", "warning": "ostrzeżenie", "critical": "KRYTYCZNE"}
_VERDICTS = {
    "removable": "pozostałość po testach",
    "partly-removable": "część to pozostałości po testach",
    "in-use": "w użyciu",
    "review": "do Twojej oceny",
}
_REASONS = {
    "dependency-not-completed": "wcześniejszy krok się nie wykonał",
    "condition-false": "nie ma nic do zrobienia",
    "apply-not-requested": "podgląd; aby wykonać, dodaj --apply",
    "not-confirmed": "brak potwierdzenia",
}
_OUTCOMES = {"changed-or-in-use": "zmienił się lub jest w użyciu", "failed": "błąd usuwania"}
_SHOWN = 15
# A sample of a few seconds says nothing about tomorrow.
_FORECAST_MINUTES = 120


def _printable(path: str) -> str:
    return path if path.isprintable() else ascii(path)


def _amount(item: Mapping, unit: str) -> str:
    if unit == "files" and item.get("files") is not None:
        return f"{item['files']:>9} plików"
    return f"{item['bytes'] / _GB:>8.1f} GB"


def _users(item: Mapping) -> str:
    names = sorted({f"{user['name']} ({user['pid']})" for user in item.get("used_by") or []})
    return f"; używa: {', '.join(names[:3])}" if names else ""


def _storage_observe(result: Mapping) -> list[str]:
    lines = []
    for row in result["filesystems"]:
        files = f", pliki {row['files']['percent']:.0f}%" if row["files"] else ""
        memory = ", w pamięci RAM" if row["in_memory"] else ""
        lines.append(
            f"{_printable(row['path'])}: miejsce {row['bytes']['percent']:.0f}%{files}{memory} "
            f"— {_LEVELS[row['level']]}"
        )
        minutes = (row.get("growth") or {}).get("minutes_to_full")
        if minutes is not None and minutes <= _FORECAST_MINUTES:
            lines.append(f"  Przy obecnym tempie limit skończy się za około {minutes} min.")
    return lines


def _storage_consumers(result: Mapping) -> list[str]:
    lines = []
    for target in result["targets"]:
        if not target["directories"] and not target["unfinished"]:
            continue
        lines.append(f"Najwięcej w {_printable(target['path'])}:")
        for item in target["directories"]:
            sign = "≥" if item["at_least"] else " "
            changed = ""
            if item.get("newest"):
                hours = max(0.0, time.time() - item["newest"]) / 3600
                changed = f"; zmiana {hours:.1f} h temu"
            lines.append(
                f" {sign}{_amount(item, target['unit'])}  {_printable(item['path'])}{changed}{_users(item)}"
            )
        if target["unfinished"]:
            names = ", ".join(map(_printable, target["unfinished"][:5]))
            lines.append(f"  Zabrakło czasu, mogą być większe: {names}. Dłużej: --set max_seconds=600")
    return lines


def _storage_classify(result: Mapping) -> list[str]:
    lines = [f"  {_printable(d['path'])}: {_VERDICTS[d['verdict']]}" for d in result["directories"]]
    if result["review"]:
        lines.append(f"Starsze pozycje, których przepływ nie usunie sam: {len(result['review'])}.")
        lines += [f"  {_printable(i['path'])}" for i in result["review"][:_SHOWN]]
    return lines


def _storage_plan(result: Mapping) -> list[str]:
    lines = [
        f"Do usunięcia: {result['count']} katalogów, {result['files']} plików, "
        f"{result['bytes'] / _GB:.1f} GB."
    ]
    lines += [f"  {i['files']:>9} plików  {_printable(i['path'])}" for i in result["items"][:_SHOWN]]
    if result["count"] > _SHOWN:
        lines.append(f"  … i {result['count'] - _SHOWN} mniejszych.")
    for step in result["next_steps"]:
        lines.append(f"Miejsce na {_printable(step['path'])} zwolnisz osobno:")
        lines += [f"  {command}" for command in step["commands"]]
    return lines


def _storage_apply(result: Mapping) -> list[str]:
    lines = [f"Usunięto {result['removed']} katalogów, zostawiono {result['kept']}."]
    for item in result["items"]:
        if item["status"] != "removed":
            lines.append(f"  {_printable(item['path'])}: {_OUTCOMES[item['status']]}")
    return lines


def _storage_verify(result: Mapping) -> list[str]:
    lines = []
    for row in result["filesystems"]:
        for label, name in (("miejsce", "bytes_percent"), ("pliki", "files_percent")):
            before = row[f"{name}_before"]
            if row[name] is not None and before is not None:
                lines.append(f"{_printable(row['path'])}, {label}: {before:.0f}% → {row[name]:.0f}%")
    return lines


def _memory_observe(result: Mapping) -> list[str]:
    lines = [
        f"RAM {result['ram_percent']:.0f}%, swap {result['swap_percent']:.0f}% "
        f"— {_LEVELS[result['level']]}"
    ]
    lines += [
        f"  Pliki w pamięci: {row['bytes'] / _GB:.1f} GB w {_printable(row['path'])}"
        for row in result["files_in_memory"][:5]
    ]
    return lines


def _memory_consumers(result: Mapping) -> list[str]:
    lines = ["Programy (RAM + swap; pamięć wspólna liczona wielokrotnie):"]
    lines += [
        f"  {g['ram_bytes'] / _GB:6.1f} + {g['swap_bytes'] / _GB:5.1f} GB  "
        f"{_printable(g['name'])} ({g['processes']})"
        for g in result["programs"]
    ]
    return lines


def _memory_advise(result: Mapping) -> list[str]:
    if not result["advice"]:
        return ["Nie znaleziono bezpiecznego sposobu na zwolnienie pamięci."]
    causes = {"files-in-memory": "Pliki trzymane w RAM", "idle-applications": "Bezczynne programy"}
    lines = []
    for item in result["advice"]:
        names = f" ({', '.join(map(_printable, item['names']))})" if item.get("names") else ""
        lines += [f"{causes[item['cause']]}{names}: {item['bytes'] / _GB:.1f} GB", f"  {item['command']}"]
    return lines


_RENDERERS = {
    "fixos://storage/observe": ("Pomiar", _storage_observe),
    "fixos://storage/consumers": ("Co zajmuje miejsce", _storage_consumers),
    "fixos://storage/classify": ("Ocena", _storage_classify),
    "fixos://storage/plan": ("Plan", _storage_plan),
    "fixos://storage/apply": ("Usuwanie", _storage_apply),
    "fixos://storage/verify": ("Sprawdzenie", _storage_verify),
    "fixos://memory/observe": ("Pomiar pamięci", _memory_observe),
    "fixos://memory/consumers": ("Co zajmuje pamięć", _memory_consumers),
    "fixos://memory/advise": ("Co można zrobić", _memory_advise),
}


def _show(record: Mapping) -> None:
    title, render = _RENDERERS[record["uri"]]
    click.echo(click.style(f"\n{title}  [{record['uri']}]", bold=True))
    if record["status"] == "completed":
        lines = render(record["result"])
    elif record["status"] == "failed":
        lines = [f"Błąd: {record['error']}"]
    else:
        lines = [f"Pominięto: {_REASONS[record['reason']]}."]
    for line in lines:
        click.echo(line)


def _confirm(step: FlowStep, results: Mapping[str, dict]) -> bool:
    planned = results.get("plan", {}).get("count")
    question = f"Usunąć {planned} katalogów z planu?" if planned else f"Wykonać {step.operation.title}?"
    return click.confirm(question, default=False)


def _overrides(pairs: tuple[str, ...]) -> dict[str, object]:
    values = {}
    for pair in pairs:
        name, sign, text = pair.partition("=")
        if not sign or not name:
            raise click.UsageError("--set wymaga postaci nazwa=wartość.")
        try:
            values[name] = yaml.safe_load(text)
        except yaml.YAMLError as error:
            raise click.UsageError(f"--set {name}: niepoprawna wartość.") from error
    return values


@click.group("flow")
def flow() -> None:
    """Przepływy URI: pomiar, przyczyna, plan, wykonanie, sprawdzenie.

    \b
    fixos flow run storage            # co zapełnia dysk i /tmp (tylko podgląd)
    fixos flow run storage --apply    # usuń pozostałości po testach z planu
    fixos flow run memory             # co zajmuje RAM i swap
    """


@flow.command("list")
def flow_list() -> None:
    """Pokaż wbudowane przepływy i ich kroki."""
    for item in builtin_flows().values():
        click.echo(f"{item.id}: {item.description}")
        for step in item.steps:
            mark = "  (wymaga --apply)" if step.operation.effect == "mutating" else ""
            click.echo(f"  {step.id:<10} {step.operation.process_uri}{mark}")


@flow.command("run")
@click.argument("name")
@click.option("--apply", "apply_changes", is_flag=True, help="Wykonaj też kroki, które coś zmieniają.")
@click.option("--yes", is_flag=True, help="Nie pytaj o potwierdzenie przy --apply.")
@click.option("--set", "pairs", multiple=True, metavar="NAZWA=WARTOŚĆ", help="Parametr kroków, np. path=/tmp.")
@click.option("--json", "json_output", is_flag=True, help="Wynik całego przebiegu jako JSON.")
def flow_run(name, apply_changes, yes, pairs, json_output):
    """Uruchom przepływ o nazwie NAME albo z pliku *.uri.flow.yaml."""
    if yes and not apply_changes:
        raise click.UsageError("--yes działa tylko z --apply.")
    if json_output and apply_changes and not yes:
        raise click.UsageError("--json z --apply wymaga też --yes.")
    try:
        report = run_flow(
            load_flow(name),
            apply=apply_changes,
            confirm=(lambda step, results: True) if yes else _confirm,
            overrides=_overrides(pairs),
            on_step=None if json_output else _show,
        )
    except FlowError as error:
        raise click.ClickException(str(error)) from error
    if json_output:
        click.echo(json.dumps(report, ensure_ascii=True, indent=2))
    if report["status"] == "failed":
        raise click.exceptions.Exit(1)
