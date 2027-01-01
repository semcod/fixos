"""Local access and boot order repair, separate from the agent and storage cleanup."""

from __future__ import annotations

import json
from typing import Any

import click

EXIT_CODES = {"failed": 5, "partial": 5, "blocked": 4, "needs_root": 3, "planned": 1}


def _access(apply: bool, only: list[str]) -> dict[str, Any]:
    try:
        import fixaccess
    except ImportError as exc:
        raise click.ClickException(
            "Wymagany działający pakiet semcod-fixaccess w środowisku FixOS."
        ) from exc
    try:
        return fixaccess.run(apply=apply, only=only or None)
    except ValueError as exc:
        known = ", ".join(("boot", *fixaccess.IDS))
        raise click.BadParameter(f"znane reguły: {known}", param_hint="--only") from exc
    except RuntimeError as exc:
        raise click.ClickException(str(exc)) from exc


def _show_boot(rows: list[dict[str, Any]]) -> None:
    from fixos.diagnostics.boot_order import REASONS

    click.echo("Kolejność startu systemu")
    for row in rows:
        reason = REASONS.get(row["reason"], row["reason"])
        click.echo(f"{row['status']:>11}  {row['path']}  {reason}")
        if row.get("backup"):
            click.echo(f"{'kopia':>11}  {row['backup']}")


@click.command("fix auto")
@click.option("--dry-run", is_flag=True, help="Pokaż plan bez zmian.")
@click.option("--json", "as_json", is_flag=True, help="Zwróć raport JSON.")
@click.option(
    "--only",
    multiple=True,
    metavar="ID",
    help="Wybierz regułę po ID, np. x11 lub boot. Opcję można powtarzać.",
)
@click.pass_context
def fix_auto(
    ctx: click.Context, dry_run: bool, as_json: bool, only: tuple[str, ...]
) -> None:
    """Napraw lokalne uprawnienia i kolejność startu systemu, bez LLM."""
    root = ctx.find_root()
    if root.params.get("version"):
        return
    if any(not rule or rule.startswith("-") for rule in only):
        raise click.BadParameter("oczekiwano ID reguły", param_hint="--only")

    apply = not (dry_run or root.params.get("dry_run"))
    access_rules = [rule for rule in only if rule != "boot"]
    # Access rules go first: an unknown ID stops the command before any change.
    access = _access(apply, access_rules) if access_rules or not only else None
    boot = None
    if not only or "boot" in only:
        from fixos.diagnostics.boot_order import check_boot_order

        boot = check_boot_order(apply=apply)

    code = max(
        access["exit_code"] if access else 0,
        *(EXIT_CODES.get(row["status"], 0) for row in boot or []),
        0,
    )
    if as_json:
        report = {
            "schema": "fixos.fix-auto.report/v1",
            "mode": "auto" if apply else "dry-run",
            "access": access,
            "boot": boot,
            "exit_code": code,
        }
        click.echo(json.dumps(report, ensure_ascii=False))
    else:
        if access:
            from fixaccess.cli import render

            render(access)
        if boot:
            _show_boot(boot)
    ctx.exit(code)
