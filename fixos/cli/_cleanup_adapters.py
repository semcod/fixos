"""CLI handlers for sibling adapter discovery and uncrash stale .pending-* cleanup."""

from __future__ import annotations

import click

from fixos.cli._cleanup_space import (
    _choose,
    _confirm_remove,
    _display_candidates,
    _echo_json,
)
from fixos.cli._cleanup_utils import _format_bytes
from fixos.diagnostics.sibling_adapters import (
    DEFAULT_UNCRASH_STALE_SECONDS,
    cleanup_uncrash_pending,
    discover_sibling_adapters,
    inspect_uncrash_storage,
)


def _display_sibling_adapters(json_output: bool) -> None:
    """Display optional sibling semcod/fix* and uncrash integration status."""
    discovery = discover_sibling_adapters()
    uncrash_storage = inspect_uncrash_storage()
    if json_output:
        _echo_json({**discovery, "uncrash_storage": uncrash_storage})
        return

    click.echo(
        click.style(
            f"Adaptery bibliotek pobocznych ({discovery['available_count']}/{discovery['total_count']} dostępne):",
            fg="cyan",
            bold=True,
        )
    )
    for row in discovery["adapters"]:
        status = "OK" if row["available"] else "BRAK"
        color = "green" if row["available"] else "yellow"
        py_info = f"py:{row['version'] or 'ok'}" if row["python_available"] else "py:-"
        cli_info = row["cli_path"] if row["cli_available"] else "cli:-"
        click.echo(
            f"  [{click.style(status, fg=color)}] {row['name']:<10} {py_info:<12} {cli_info}"
        )
        click.echo(f"      funkcje: {', '.join(row['capabilities'])}")

    if uncrash_storage["present"]:
        pending = uncrash_storage["pending"]
        receipt = uncrash_storage.get("retention_receipt")
        click.echo()
        click.echo(
            click.style(
                f"Uncrash snapshots (źródło: {uncrash_storage['source']}, "
                "zweryfikowane snapshoty chronione):",
                fg="cyan",
                bold=True,
            )
        )
        if receipt:
            click.echo(
                f"  Polityka retencji: {receipt.get('retention_seconds')} s, "
                f"ostatni przebieg: {receipt.get('observed_at')}, "
                f"expiredCount={receipt.get('expired_count')}"
            )
        click.echo(
            f"  Stare katalogi .pending-*: {pending['stale_count']}/{pending['pending_count']} "
            f"({_format_bytes(int(pending['total_bytes'] or 0))})"
        )


def _cleanup_uncrash_pending(
    json_output: bool,
    dry_run: bool,
    list_only: bool,
    yes: bool,
    *,
    stale_after_seconds: int = DEFAULT_UNCRASH_STALE_SECONDS,
) -> None:
    """Inspect and safely prune only stale uncrash ``.pending-*`` staging dirs."""
    try:
        report = inspect_uncrash_storage(stale_after_seconds=stale_after_seconds)
    except ValueError as exc:
        if json_output:
            _echo_json({"error": str(exc), "stale_after_seconds": stale_after_seconds})
        else:
            click.echo(click.style(f"Błąd: {exc}", fg="red"))
        return

    stale_entries = [
        entry
        for entry in (report["pending"].get("entries") or [])
        if entry.get("state") == "stale"
    ]
    candidates = [
        {
            "description": entry["id"],
            "path": f"{report['snapshots_root']}/{entry['id']}",
            "entry": entry,
            "size_bytes": int(entry.get("bytes") or 0),
            "note": (
                f"wiek {float(entry.get('age_seconds') or 0) / 86400:.1f} dni"
                + (" (rozmiar ucięty)" if entry.get("truncated") else "")
            ),
        }
        for entry in stale_entries
    ]

    if json_output and (dry_run or list_only or not candidates or not yes):
        _echo_json(
            {
                **report,
                "dry_run": dry_run,
                "list_only": list_only,
                "stale_candidates": stale_entries,
                "stale_total_bytes": sum(c["size_bytes"] for c in candidates),
            }
        )
        return

    receipt = report.get("retention_receipt")
    if not report["present"]:
        click.echo(click.style("Brak katalogu snapshotów uncrash.", fg="green"))
        return
    if receipt:
        click.echo(
            f"Uncrash retencja: {receipt.get('retention_seconds')} s, "
            f"ostatni przebieg: {receipt.get('observed_at')}, "
            f"expiredCount={receipt.get('expired_count')} "
            "(zweryfikowane snapshoty pozostają chronione)."
        )
    if not candidates:
        click.echo(
            click.style(
                f"Brak starych katalogów .pending-* (> {stale_after_seconds} s).",
                fg="green",
            )
        )
        return

    _display_candidates(
        f"Stare katalogi uncrash .pending-* (> {stale_after_seconds} s, źródło: {report['source']}):",
        candidates,
    )
    if list_only:
        return
    selected = list(range(len(candidates))) if yes else _choose(candidates, "Numery do usunięcia (np. 1,2, all)")
    if not selected:
        click.echo("Pominięto.")
        return
    selected_ids = [candidates[idx]["description"] for idx in selected]
    if dry_run:
        outcome = cleanup_uncrash_pending(
            stale_after_seconds=stale_after_seconds,
            dry_run=True,
            selected_ids=selected_ids,
        )
        click.echo(
            click.style(
                f"[DRY-RUN] Kandydaci do usunięcia pod blokadą uncrash: {len(outcome['candidates'])} "
                f"({_format_bytes(sum(int(c.get('bytes') or 0) for c in outcome['candidates']))})",
                fg="cyan",
            )
        )
        return
    if not yes and not _confirm_remove():
        click.echo("Anulowano.")
        return

    outcome = cleanup_uncrash_pending(
        stale_after_seconds=stale_after_seconds,
        dry_run=False,
        selected_ids=selected_ids,
    )
    if json_output:
        _echo_json(outcome)
        return
    if outcome["errors"]:
        for err in outcome["errors"]:
            click.echo(click.style(f"  Błąd: {err}", fg="red"))
    if outcome["removed"]:
        click.echo(
            click.style(
                f"Usunięto {len(outcome['removed'])} starych katalogów .pending-* "
                f"({_format_bytes(outcome['removed_bytes'])}).",
                fg="green",
            )
        )
    if outcome["skipped"]:
        click.echo(
            click.style(
                f"Pominięto (zmienione lub niedopuszczalne): {', '.join(outcome['skipped'])}",
                fg="yellow",
            )
        )
