"""CLI handler for superseded program releases (``--releases-old``)."""

from __future__ import annotations

from pathlib import Path

import click

from fixos.cli._cleanup_space import _confirm_remove, _echo_json
from fixos.cli._cleanup_utils import _format_bytes
from fixos.diagnostics import release_stores


def _cleanup_releases(
    json_output: bool,
    dry_run: bool,
    list_only: bool,
    yes: bool,
    *,
    match: str | None = None,
    min_age_days: float = release_stores.MIN_AGE_DAYS,
) -> None:
    """Show superseded releases; remove them only in one store named by ``match``."""
    home = Path.home()
    stores = [
        store
        for store in release_stores.find_stores(home)
        if not match or match in str(store)
    ]
    remove = yes and not dry_run and not list_only
    if remove and not match:
        raise click.UsageError(
            "--releases-old --yes wymaga --match ze ścieżką jednego magazynu."
        )
    if remove and len(stores) != 1:
        names = ", ".join(str(store) for store in stores) or "brak"
        raise click.UsageError(
            f"--match musi wskazać dokładnie jeden magazyn, pasują: {names}"
        )
    try:
        used, unreadable = release_stores.used_revisions(home)
    except release_stores.SearchIncomplete as error:
        raise click.ClickException(
            f"Nie sprawdzono wszystkich odwołań ({error}). Nic nie usunięto."
        ) from error

    plans = []
    for store in stores:
        plan = release_stores.plan_store(store, used, min_age_days=min_age_days)
        # Without a chosen store the sizes of every release would take too long.
        sizes = (
            {name: release_stores._size(store / name) for name in plan["removable"]}
            if match
            else {}
        )
        plans.append(
            {**plan, "sizes": sizes, "bytes": sum(sizes.values()) if match else None}
        )
    report = {"stores": plans, "unreadable": unreadable, "removed": [], "failed": {}}

    if not json_output:
        for plan in plans:
            count = len(plan["removable"])
            size = (
                f", {_format_bytes(plan['bytes'])}" if plan["bytes"] is not None else ""
            )
            click.echo(
                f"{plan['store']}: bez odwołań {count} z {count + len(plan['kept'])}{size}"
            )
            for name in plan["removable"] if match else ():
                click.echo(f"    {name}")
        for path in unreadable:
            click.echo(f"  Brak prawa odczytu, nie sprawdzono: {path}")
        click.echo(
            "Nie sprawdzono baz danych i archiwów. Sprawdź listę przed usunięciem."
        )
        if not remove:
            click.echo(
                "Usuń w jednym magazynie: fixos cleanup --releases-old --match <ścieżka> --yes"
            )

    interactive = (
        bool(match)
        and len(stores) == 1
        and not (json_output or dry_run or list_only or yes)
    )
    if interactive and plans[0]["removable"] and _confirm_remove():
        remove = True
    if remove:
        for name in plans[0]["removable"]:
            try:
                release_stores.remove_release(stores[0], name)
                report["removed"].append(name)
            except (OSError, ValueError) as error:
                report["failed"][name] = str(error)
    if json_output:
        _echo_json(report)
    elif remove:
        click.echo(
            f"Usunięto wydań: {len(report['removed'])}, błędy: {len(report['failed'])}"
        )
        for name, reason in report["failed"].items():
            click.echo(f"  {name}: {reason}")
    if report["failed"]:
        raise SystemExit(1)
