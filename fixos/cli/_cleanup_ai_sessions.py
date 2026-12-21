"""CLI handler for opt-in AI agent session retention cleanup (--ai-sessions)."""

from __future__ import annotations

from collections.abc import Sequence

import click

from fixos.cli._cleanup_space import (
    _choose,
    _confirm_remove,
    _display_candidates,
    _echo_json,
)
from fixos.cli._cleanup_utils import _format_bytes
from fixos.diagnostics.ai_sessions import (
    DEFAULT_AI_SESSIONS_RETENTION_DAYS,
    clean_ai_sessions,
    scan_ai_sessions,
)


def _cleanup_ai_sessions(
    json_output: bool,
    dry_run: bool,
    list_only: bool,
    yes: bool,
    *,
    days: int = DEFAULT_AI_SESSIONS_RETENTION_DAYS,
    match: Sequence[str] | None = None,
) -> None:
    """Scan and optionally clean old Codex/Antigravity/Claude session stores."""
    try:
        reports = scan_ai_sessions(days=int(days), sources=match or None)
    except ValueError as exc:
        if json_output:
            _echo_json({"error": str(exc), "days": days})
        else:
            click.echo(click.style(f"Błąd: {exc}", fg="red"))
        return

    candidates = [
        {
            "description": rep.label,
            "path": rep.root,
            "report": rep,
            "size_bytes": rep.reclaimable_bytes,
            "note": (
                f"{len(rep.candidates)} pozycji > {days} dni, "
                f"zachowanych {rep.kept_count}"
                + (
                    f", pominięto otwarte: {rep.skipped_open_count}"
                    if rep.skipped_open_count
                    else ""
                )
            ),
        }
        for rep in reports
        if rep.candidates
    ]

    if json_output and (dry_run or list_only or not candidates or not yes):
        _echo_json(
            {
                "days": int(days),
                "dry_run": dry_run,
                "list_only": list_only,
                "total_candidates": sum(len(rep.candidates) for rep in reports),
                "total_reclaimable_bytes": sum(rep.reclaimable_bytes for rep in reports),
                "skipped_open_count": sum(rep.skipped_open_count for rep in reports),
                "stores": [rep.as_dict() for rep in reports],
            }
        )
        return

    if not candidates:
        click.echo(
            click.style(
                f"Brak sesji i konwersacji AI starszych niż {days} dni.",
                fg="green",
            )
        )
        return

    if not json_output:
        _display_candidates(
            f"Sesje i konwersacje AI starsze niż {days} dni (chronione otwarte i metadane):",
            candidates,
        )

    if list_only:
        return

    selected = (
        list(range(len(candidates)))
        if yes
        else _choose(candidates, "Numery źródeł AI do wyczyszczenia (np. 1,2, all)")
    )
    if not selected:
        click.echo("Pominięto.")
        return

    chosen_reports = [candidates[idx]["report"] for idx in selected]
    if dry_run:
        result = clean_ai_sessions(chosen_reports, days=int(days), dry_run=True)
        click.echo(
            click.style(
                f"[DRY-RUN] Do zwolnienia: {_format_bytes(result.bytes_freed)} "
                f"({sum(len(r.candidates) for r in chosen_reports)} pozycji).",
                fg="cyan",
            )
        )
        return

    if not yes and not _confirm_remove():
        click.echo("Anulowano.")
        return

    result = clean_ai_sessions(chosen_reports, days=int(days), dry_run=False)
    if json_output:
        _echo_json(result.as_dict())
        return

    style = "green" if not result.errors else "yellow"
    click.echo(
        click.style(
            f"Wyczyszczono {result.removed_count} pozycji sesji AI; "
            f"zwolniono {_format_bytes(result.bytes_freed)}"
            + (
                f" (pominięto otwarte: {result.skipped_open_count})"
                if result.skipped_open_count
                else ""
            ),
            fg=style,
        )
    )
    for err in result.errors[:10]:
        click.echo(click.style(f"  Błąd: {err}", fg="yellow"))
