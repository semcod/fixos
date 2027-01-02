"""
Cleanup command for fixOS CLI - service data cleanup with detailed flatpak support.

Sub-modules (split from the original monolith):
  _cleanup_utils.py   – shared parsers & formatters
  _cleanup_flatpak.py – Flatpak-specific cleanup
  _cleanup_snap.py    – Snap package management
  _cleanup_home.py    – Home directory analysis
  _cleanup_system.py  – Full-system analysis, filtering, interactive select
  _cleanup_space.py   – Disk-space reclaim (snap revs, journal, cache, VM/IDE)
"""

import math
import re
import sys
import threading
import time
from collections.abc import Sequence
from contextlib import nullcontext, redirect_stdout

import click

from fixos.cli._cleanup_adapters import (
    _cleanup_uncrash_pending,
    _display_sibling_adapters,
)
from fixos.cli._cleanup_ai_sessions import _cleanup_ai_sessions
from fixos.cli._cleanup_artifacts import _cleanup_artifacts
from fixos.cli._cleanup_docker_volumes import _cleanup_docker_volumes

# Re-export public symbols used by fixos.cli (backward-compat)
from fixos.cli._cleanup_flatpak import _cleanup_flatpak_detailed
from fixos.cli._cleanup_free_target import (
    TierResult,
    default_free_target_gb,
    docker_buildcache_tier,
    docker_prune_dangling,
    docker_remove_ephemeral_unused_images,
    docker_remove_unused_old_images,
    find_stale_release_caches,
    print_privileged_hints,
    remove_release_caches,
    run_free_target_ladder,
)
from fixos.cli._cleanup_releases import _cleanup_releases
from fixos.cli._cleanup_space import (
    _cleanup_docker_buildcache,
    _cleanup_gitive,
    _cleanup_jetbrains,
    _cleanup_journal,
    _cleanup_libvirt,
    _cleanup_projects_old,
    _cleanup_snap_old,
    _cleanup_state_old,
    _cleanup_syslog,
    _cleanup_thumbnails,
    _cleanup_tmp,
    _cleanup_trash,
    _cleanup_user_cache,
    _display_cleanup_policies,
)
from fixos.cli._cleanup_system import _cleanup_full_system
from fixos.cli._cleanup_utils import _format_bytes, _parse_numeric_range_set
from fixos.cli._cleanup_venvs import _cleanup_venvs
from fixos.constants import (
    DEFAULT_CLEANUP_THRESHOLD_MB,
    DEFAULT_STATE_OLD_DAYS,
    DEFAULT_THUMBNAILS_UNUSED_DAYS,
    DEFAULT_TMP_UNUSED_DAYS,
    DEFAULT_TRASH_UNUSED_DAYS,
    PROJECT_SCAN_STALE_DAYS,
)
from fixos.core.service_cleanup_usecase import (
    CleanupCliRequest,
    CleanupRouteDecision,
    ServiceCleanupPlan,
    StaleServicePinError,
    StaleServicePins,
    execute_service_cleanup,
    filter_stale_service_candidates,
    normalize_service_pin_name,
    plan_service_cleanup,
    resolve_cleanup_route,
    verify_service_cleanup_readback,
)
from fixos.diagnostics.ai_sessions import DEFAULT_AI_SESSIONS_RETENTION_DAYS
from fixos.diagnostics.docker_startup_optimizer import (
    DEFAULT_DOCKER_STALE_SERVICE_DAYS,
    DockerStartupOptimizer,
)
from fixos.diagnostics.orphaned_workloads import (
    DEFAULT_ORPHANED_PROJECT_DAYS,
    DEFAULT_STALE_PROCESS_HOURS,
    OrphanedWorkloadCleaner,
)
from fixos.diagnostics.service_cleanup import (
    DEFAULT_DOCKER_NETWORK_AGE_DAYS,
    DEFAULT_DOCKER_OLD_UNUSED_DAYS,
    DEFAULT_OLLAMA_OLD_UNUSED_DAYS,
    PRUNE_UNREFERENCED,
    ServiceCleaner,
)
from fixos.diagnostics.service_scanner import ServiceDataScanner
from fixos.orphan_pins import OrphanProjectPinError, OrphanProjectPins

# ── Service display helpers ───────────────────────────────────────────────


def _display_cleanup_summary(plan: dict, threshold: int) -> None:
    """Display cleanup plan summary header."""
    click.echo(click.style(f"\nSkanowanie usług (próg: {threshold} MB)...", fg="cyan"))
    click.echo(click.style(f"{'═' * 60}", fg="cyan"))
    for warning in plan.get("warnings", []):
        click.echo(click.style(f"⚠️  {warning}", fg="yellow", bold=True))

    if plan["services_found"] == 0:
        click.echo(click.style("\nNie znaleziono usług powyżej progu.", fg="green"))
        return

    click.echo(f"Znaleziono {plan['services_found']} usług:")
    click.echo(f"  Całkowity rozmiar: {plan['total_size_gb']:.2f} GB")
    click.echo(
        click.style(
            f"  Bezpieczne do usunięcia: {plan['safe_cleanup_gb']:.2f} GB", fg="green"
        )
    )
    if plan.get("safe_prune_gb"):
        click.echo(
            click.style(
                f"  Prune nieużywanych pakietów (pnpm/conda): skanowano "
                f"{plan['safe_prune_gb']:.2f} GB, faktyczny odzysk znany po wykonaniu",
                fg="green",
            )
        )
    click.echo(
        click.style(
            f"  Do rozważenia: {plan['requires_review_gb']:.2f} GB", fg="yellow"
        )
    )
    click.echo(
        click.style(
            f"  Chronione/mieszane (nie do automatycznego usunięcia): "
            f"{plan.get('dangerous_gb', 0):.2f} GB",
            fg="red",
            bold=True,
        )
    )
    reclaimable = plan.get("manager_reported_reclaimable_gb", 0)
    if reclaimable:
        click.echo(
            click.style(
                f"  Odzyskiwalne wg menedżerów usług (informacyjnie, nie plan "
                f"automatyczny): {reclaimable:.2f} GB",
                fg="cyan",
            )
        )
    click.echo()


_RISK_LABELS = {
    "safe": ("(bezpieczne)", "green"),
    "review": ("(do rozważenia)", "yellow"),
    "dangerous": ("(CHRONIONE — dane rzeczywiste lub mieszane)", "red"),
}


_TERMINAL_ESCAPE_RE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|[@-_])")


def _clean_terminal_input(value: str) -> str:
    """Remove terminal control sequences before Click validates user input."""
    return _TERMINAL_ESCAPE_RE.sub("", value)


def _display_service_item(svc: dict) -> None:
    """Display a single service item with details."""
    size_str = _size_str(svc)
    risk = svc.get("risk_level") or ("safe" if svc["safe_to_cleanup"] else "review")
    safe_text, safe_color = _RISK_LABELS.get(risk, _RISK_LABELS["review"])

    click.echo(f"  {click.style(svc['name'], fg='yellow', bold=True)} - {size_str}")
    click.echo(f"   {svc['description']}")
    paths = svc.get("details", {}).get("paths") or [svc["path"]]
    if len(paths) > 1:
        click.echo(f"   Ścieżki ({len(paths)}):")
        for path in paths:
            click.echo(f"     • {path}")
    else:
        click.echo(f"   Ścieżka: {svc['path']}")
    click.echo(
        f"   {click.style(safe_text, fg=safe_color, bold=(risk == 'dangerous'))}"
    )

    # Show details for specific services
    if svc.get("details"):
        if svc["service_type"] == "docker" and svc["details"].get("components"):
            usage = svc["details"].get("usage", {})
            if usage:
                click.echo("   Docker (łącznie / aktywne / rozmiar / odzyskiwalne):")
                for kind, row in usage.items():
                    click.echo(
                        f"     • {kind}: {row.get('total', 0)} / "
                        f"{row.get('active', 0)} / {row.get('size_gb', 0):.2f} GB / "
                        f"{row.get('reclaimable_gb', 0):.2f} GB"
                    )
            else:
                click.echo(f"   Komponenty: {svc['details']['components']}")
        elif svc["service_type"] == "docker" and svc["details"].get("fast_inventory"):
            _display_docker_inventory(svc["details"]["fast_inventory"])
        elif svc["service_type"] == "ollama" and svc["details"].get("models"):
            models = svc["details"]["models"]
            if models:
                click.echo(
                    f"   Modele: {', '.join(models[:3])}{'...' if len(models) > 3 else ''}"
                )
    click.echo()


def _display_docker_inventory(inventory: dict) -> None:
    """Show what a timed-out `docker system df` could not size."""
    click.echo("   Docker — szybki spis (bez rozmiarów wolumenów):")
    pairs = (
        ("obrazy", "images", "dangling_images", "wiszących"),
        ("kontenery", "containers", "stopped_containers", "zatrzymanych"),
        ("wolumeny", "volumes", "dangling_volumes", "nieużywanych — dane, tylko ręcznie"),
    )
    for label, total_key, part_key, part_label in pairs:
        if total_key in inventory:
            part = inventory.get(part_key)
            suffix = f" ({part} {part_label})" if part is not None else ""
            click.echo(f"     • {label}: {inventory[total_key]}{suffix}")
    if "images_gb" in inventory:
        click.echo(
            f"     • rozmiar obrazów: {inventory['images_gb']:.2f} GB (usunięcie nieużywanych "
            f"zwolni co najmniej {inventory.get('unused_images_min_gb', 0):.2f} GB)"
        )
    if "build_cache_total_gb" in inventory:
        click.echo(
            f"     • cache buildów: {inventory['build_cache_total_gb']:.2f} GB "
            f"(odzyskiwalne {inventory.get('build_cache_reclaimable_gb', 0):.2f} GB)"
        )


def _error_message(result: dict) -> str:
    """Human-readable failure reason, even when the command's own stderr was
    empty (e.g. suppressed with 2>/dev/null inside the cleanup command
    itself) — a bare nonzero exit code beats a silently blank "Błąd: "."""
    error = result.get("error")
    if error:
        return error
    returncode = result.get("returncode")
    if returncode is not None:
        return f"polecenie zakończyło się kodem {returncode} bez komunikatu błędu"
    return "nieznany błąd"


def _execute_planned_cleanup(scanner, svc: dict, *, dry_run: bool = False) -> dict:
    """Run a planned cleanup entry (including age-bounded docker/ollama actions)."""
    kind = svc.get("cleanup_kind")
    cleaner = ServiceCleaner(scanner)
    if kind == "ollama-old":
        return cleaner.cleanup_ollama_old_unused(
            days=int(svc.get("days") or DEFAULT_OLLAMA_OLD_UNUSED_DAYS),
            dry_run=dry_run,
        )
    if kind == "docker-unused":
        return cleaner.cleanup_docker_unused(
            dry_run=dry_run,
            include_networks=True,
        )
    if kind == "docker-containers":
        return cleaner.cleanup_docker_containers(dry_run=dry_run)
    if kind == "docker-old":
        return cleaner.cleanup_docker_old_unused(
            days=int(svc.get("days") or DEFAULT_DOCKER_OLD_UNUSED_DAYS),
            dry_run=dry_run,
            include_networks=True,
        )
    if kind == "docker-networks":
        planned_networks = (svc.get("details") or {}).get("orphan_networks") or []
        return cleaner.cleanup_docker_networks(
            days=int(svc.get("days") or DEFAULT_DOCKER_NETWORK_AGE_DAYS),
            dry_run=dry_run,
            network_ids=[network["id"] for network in planned_networks] or None,
        )
    if kind == "docker-buildcache":
        return cleaner.cleanup_docker_buildcache(dry_run=dry_run)
    if kind == "tmp":
        days = float(svc.get("days") or DEFAULT_TMP_UNUSED_DAYS)
        return cleaner.cleanup_tmp(days=days, dry_run=dry_run)
    if kind == "trash":
        days = float(svc.get("days") or DEFAULT_TRASH_UNUSED_DAYS)
        return cleaner.cleanup_trash(days=days, dry_run=dry_run)
    if kind == "thumbnails":
        days = float(svc.get("days") or DEFAULT_THUMBNAILS_UNUSED_DAYS)
        return cleaner.cleanup_thumbnails(days=days, dry_run=dry_run)
    return scanner.cleanup_service(
        svc["service_type"],
        dry_run=dry_run,
        planned_service=svc,
    )


def _display_dry_run_result(result: dict) -> None:
    """Show what a simulated planned cleanup would do."""
    if not result.get("success", False):
        click.echo(click.style(f"  Błąd: {_error_message(result)}", fg="red"))
        return
    if "space_freed_gb" not in result:
        click.echo(
            click.style(
                "  Błąd: niekompletny wynik symulacji (brak estymaty odzyskanego miejsca)",
                fg="red",
            )
        )
        return
    click.echo(click.style("  Symulacja — nic nie usunięto.", fg="cyan"))
    for line in (result.get("output") or "").strip().splitlines()[:4]:
        click.echo(f"    {line}")
    estimate = float(result.get("space_freed_gb", 0) or 0)
    if estimate > 0:
        click.echo(f"    Szacowane maksimum do odzyskania: {estimate:.2f} GB")


def _present_safe_cleanup_item(svc: dict, result: dict, *, dry_run: bool) -> None:
    """Render CLI output for a single safe service cleanup outcome."""
    if dry_run:
        _display_dry_run_result(result)
    elif result["success"]:
        freed = float(result.get("space_freed_gb", 0) or 0)
        if freed > 0:
            click.echo(click.style(f"  Zwolniono {freed:.2f} GB", fg="green"))
        elif result.get("network_cleanup"):
            click.echo(
                click.style(
                    "  Czyszczenie obrazów/cache zakończone; wynik sieci poniżej.",
                    fg="green",
                )
            )
        elif svc.get("reclaim") == PRUNE_UNREFERENCED:
            click.echo(
                click.style(
                    "  Brak mierzalnej zmiany (0.00 GB) — prune usuwa tylko pakiety "
                    "nieużywane przez projekty/środowiska; pozostałe są w użyciu.",
                    fg="yellow",
                )
            )
        else:
            click.echo(
                click.style(
                    "  Brak mierzalnej zmiany rozmiaru (0.00 GB) — "
                    "komenda zakończyła się OK, ale cache mógł być już pusty "
                    "albo filtr wieku nic nie trafił.",
                    fg="yellow",
                )
            )
            note = (result.get("output") or result.get("error") or "").strip()
            if note:
                for line in note.splitlines()[:4]:
                    click.echo(f"    {line}")
    else:
        click.echo(click.style(f"  Błąd: {_error_message(result)}", fg="red"))
    network_result = result.get("network_cleanup")
    if network_result:
        _display_docker_network_result(
            network_result,
            dry_run=dry_run,
            title="  Docker — osierocone sieci",
        )


def _execute_safe_cleanup(
    services: list,
    scanner,
    dry_run: bool = False,
    *,
    service_plan: ServiceCleanupPlan | None = None,
) -> float:
    """Execute cleanup for safe-to-remove services. Returns total space freed in GB."""
    effective_plan = service_plan or ServiceCleanupPlan(
        raw_plan={
            "services": list(services),
            "services_found": len(services),
            "total_size_gb": sum(float(s.get("size_gb", 0.0) or 0.0) for s in services),
        },
        services_found=len(services),
        total_size_gb=round(sum(float(s.get("size_gb", 0.0) or 0.0) for s in services), 4),
        safe_services=list(services),
        requires_review=[],
        dangerous=[],
    )

    def _run_and_present(svc: dict, is_dry: bool) -> dict:
        click.echo(f"Czyszczenie {svc.get('name') or svc['service_type']}...")
        result = _execute_planned_cleanup(scanner, svc, dry_run=is_dry)
        _present_safe_cleanup_item(svc, result, dry_run=is_dry)
        return result

    execution = execute_service_cleanup(
        effective_plan,
        runner=_run_and_present,
        selected_services=services,
        consent_granted=True,
        dry_run=dry_run,
    )
    if service_plan is not None and not dry_run and hasattr(scanner, "get_cleanup_plan"):
        verify_service_cleanup_readback(scanner, service_plan, execution)
    return execution.space_freed_gb


def _format_hint_line(hint: str) -> None:
    """Print a single cleanup hint line with appropriate styling."""
    if hint.startswith("  "):
        click.echo(click.style(hint, fg="cyan"))
    elif hint.startswith(("🔥", "🐳", "🤖")):
        click.echo(click.style(f"\n    {hint}", fg="yellow", bold=True))
    elif hint.startswith("💡"):
        click.echo(click.style(f"    {hint}", fg="green"))
    elif hint.startswith("⚠️"):
        click.echo(click.style(f"    {hint}", fg="red"))
    elif hint.startswith("📊"):
        click.echo(click.style(f"    {hint}", fg="blue"))
    else:
        click.echo(click.style(f"    {hint}", fg="white"))


def _display_service_group(
    service_type: str,
    svcs: list,
    type_map: dict,
    *,
    show_cleanup_commands: bool = True,
) -> None:
    """Display a single service group with cleanup commands and hints."""
    from fixos.diagnostics.service_cleanup import ServiceCleaner

    total_size = sum(s.get("size_gb", 0) for s in svcs)
    click.echo(f"\n  • {service_type.title()}: {total_size:.2f} GB")

    command_key = "cleanup_command" if show_cleanup_commands else "preview_command"
    unique_commands = sorted(
        {s.get(command_key, "") for s in svcs if s.get(command_key)}
    )
    if unique_commands:
        label = "Komenda" if show_cleanup_commands else "Bezpieczny podgląd"
        click.echo(f"    {label}:")
        for cmd in unique_commands[:2]:
            click.echo(f"      {cmd}")
        if len(unique_commands) > 2:
            click.echo(f"      ... (+{len(unique_commands) - 2} more commands)")

    service_enum = type_map.get(service_type.lower())
    if service_enum:
        hints = ServiceCleaner.get_cleanup_hints(service_enum, total_size)
        if hints:
            click.echo()
            for hint in hints:
                _format_hint_line(hint)


def _group_by_service_type(services: list) -> dict:
    groups: dict = {}
    for svc in services:
        service_type = svc.get("service_type", "unknown")
        groups.setdefault(service_type, []).append(svc)
    return groups


def _display_unsafe_services(services: list) -> None:
    """Display services that are worth a look before deleting (reinstallable
    apps, long-unused tool data, unrecognized cache directories)."""
    from fixos.diagnostics.service_scanner import ServiceType

    click.echo()
    click.echo(click.style("Do rozważenia (nie usuwane automatycznie):", fg="yellow"))

    type_map = {
        "flatpak": ServiceType.FLATPAK,
        "generic_cache": ServiceType.GENERIC_CACHE,
    }

    for service_type, svcs in _group_by_service_type(services).items():
        _display_service_group(service_type, svcs, type_map)

    click.echo()
    click.echo(
        click.style(
            "💡 Wskazówki: Powyższe komendy są zwykle bezpieczne (usuwają nieużywane "
            "wersje/runtime) i mogą odzyskać dużo miejsca — warto jednak zerknąć "
            "zanim je uruchomisz",
            fg="green",
        )
    )


def _display_dangerous_services(services: list) -> None:
    """Display services holding real installed application data (models,
    containers/volumes, editor extensions, VM disks) rather than a cache.

    Never auto-cleaned in bulk. Shown separately with an explicit warning so
    it can't be mistaken for one of the "safe" cache entries.
    """
    from fixos.diagnostics.service_scanner import ServiceType

    if not services:
        return

    click.echo()
    click.echo(
        click.style(
            "⚠️  Chronione lub mieszane dane (wymaga świadomego wyboru elementów):",
            fg="red",
            bold=True,
        )
    )
    click.echo(
        click.style(
            "   Ta grupa może łączyć dane aktywne z cache (np. Docker) albo "
            "zawierać modele AI, wolumeny, dyski maszyn wirtualnych i "
            "rozszerzenia. fixOS pokazuje bezpieczny podgląd, ale nie proponuje "
            "już zbiorczego kasowania całej grupy.",
            fg="red",
        )
    )

    type_map = {
        "docker": ServiceType.DOCKER,
        "containerd": ServiceType.CONTAINERD,
        "podman": ServiceType.PODMAN,
        "ollama": ServiceType.OLLAMA,
        "lmstudio": ServiceType.LMSTUDIO,
        "huggingface": ServiceType.HUGGINGFACE,
        "jupyter": ServiceType.JUPYTER,
        "minikube": ServiceType.MINIKUBE,
        "appimage": ServiceType.APPIMAGE,
        "virtualbox": ServiceType.VBOX,
        "vmware": ServiceType.VMWARE,
        "steam": ServiceType.STEAM,
        "cursor": ServiceType.CURSOR,
        "vscode": ServiceType.VSCODE,
    }

    for service_type, svcs in _group_by_service_type(services).items():
        _display_service_group(
            service_type,
            svcs,
            type_map,
            show_cleanup_commands=False,
        )

    click.echo()
    click.echo(
        click.style(
            "   Aby usunąć pojedynczą usługę świadomie: "
            "fixos cleanup -c <usluga> (poprzedź --dry-run, by zobaczyć co zrobi)",
            fg="yellow",
        )
    )


def _single_service_target(service_name: str, scanner) -> dict | None:
    """Resolve ``cleanup -c NAME`` to the safest executable scanned entry.

    Some service types expose both rebuildable cache and protected data.  The
    direct command must pin execution to the cache entry instead of warning
    about extensions/models and then letting a rescan pick whichever entry is
    largest.
    """
    from fixos.diagnostics.service_scanner import ServiceType

    try:
        service_enum = ServiceType(service_name)
    except ValueError:
        return None

    entries = scanner.scan_service(service_enum)
    if not entries:
        return None

    risk_order = {"safe": 0, "review": 1, "dangerous": 2}
    executable = [
        item for item in entries if item.can_cleanup and item.cleanup_command.strip()
    ]
    candidates = executable or entries
    selected = min(
        candidates,
        key=lambda item: (risk_order.get(item.risk_level, 1), -item.size_mb),
    )
    return {
        "service_type": selected.service_type.value,
        "name": selected.name,
        "path": selected.path,
        "size_mb": selected.size_mb,
        "size_gb": selected.size_gb,
        "description": selected.description,
        "can_cleanup": selected.can_cleanup,
        "cleanup_command": selected.cleanup_command,
        "preview_command": selected.preview_command,
        "safe_to_cleanup": selected.safe_to_cleanup,
        "risk_level": selected.risk_level,
        "impact": selected.impact,
        "items_count": selected.items_count,
        "details": selected.details,
    }


def _cleanup_single_service(
    service_name: str, scanner, json_output: bool, dry_run: bool, yes: bool = False
) -> None:
    """Handle cleanup of a single specific service."""
    target = _single_service_target(service_name, scanner)

    if json_output:
        result = scanner.cleanup_service(
            service_name,
            dry_run=dry_run,
            planned_service=target,
        )
        import json

        click.echo(json.dumps(result, indent=2, default=str))
        return

    if target is None:
        click.echo(
            click.style(
                f"Nie znaleziono danych {service_name} powyżej progu.",
                fg="yellow",
            )
        )
        return

    if not target["can_cleanup"] or not target["cleanup_command"].strip():
        click.echo(
            click.style(
                f"{target['name']}: zbiorcze czyszczenie jest wyłączone, "
                "ponieważ wpis zawiera chronione dane.",
                fg="yellow",
                bold=True,
            )
        )
        if target.get("preview_command"):
            click.echo(f"  Bezpieczny podgląd: {target['preview_command']}")
        click.echo("  Usuń ręcznie tylko konkretny, wcześniej sprawdzony element.")
        return

    if not dry_run and target.get("risk_level") == "dangerous":
        click.echo(
            click.style(
                f"⚠️  {target['name']} zawiera dane mieszane. fixOS wykona "
                "wyłącznie ograniczoną operację pokazaną poniżej:",
                fg="red",
                bold=True,
            )
        )
        click.echo(f"  {target['cleanup_command']}")
        if not yes and not click.confirm(
            f"Wykonać ograniczone czyszczenie {target['name']}?"
        ):
            click.echo("Anulowano.")
            return

    click.echo(click.style(f"Czyszczenie usługi: {target['name']}", fg="yellow"))
    if dry_run:
        click.echo(click.style("[TRYB DRY-RUN] - brak faktycznych zmian", fg="cyan"))

    result = scanner.cleanup_service(
        service_name,
        dry_run=dry_run,
        planned_service=target,
    )

    if result["success"]:
        if dry_run:
            click.echo(
                click.style(f"Symulacja dla {service_name} zakończona", fg="green")
            )
            if result.get("output"):
                click.echo(f"  {result['output']}")
            if result["space_freed_gb"] > 0:
                estimate = (
                    f"  Szacowane maksimum do odzyskania: "
                    f"{result['space_freed_gb']:.2f} GB"
                )
                if service_name == "docker":
                    estimate += (
                        " (cały odzyskiwalny cache buildów wg Docker; "
                        "filtr >7 dni zwykle usunie mniej)"
                    )
                click.echo(estimate)
        else:
            click.echo(
                click.style(f"Zakończono czyszczenie {service_name}", fg="green")
            )
            if result["space_freed_gb"] > 0:
                click.echo(f"  Zwolniono: {result['space_freed_gb']:.2f} GB")
    else:
        click.echo(click.style(f"Błąd: {_error_message(result)}", fg="red"))
        if result.get("output"):
            click.echo(f"Output: {result['output']}")


def _cleanup_docker_all_unused(scanner, json_output: bool, dry_run: bool) -> None:
    """Prune all unused Docker images/cache plus orphaned networks."""
    result = ServiceCleaner(scanner).cleanup_docker_unused(
        dry_run=dry_run,
        include_networks=True,
    )

    if json_output:
        import json

        click.echo(json.dumps(result, indent=2, default=str))
        return

    click.echo(
        click.style(
            "Docker — nieużywane obrazy, build cache i osierocone sieci",
            fg="yellow",
        )
    )
    click.echo(f"  Komenda obrazów/cache: {result.get('command')}")
    if dry_run:
        click.echo(click.style("[TRYB DRY-RUN] - brak faktycznych zmian", fg="cyan"))

    if result.get("success"):
        if dry_run:
            click.echo(click.style("Symulacja zakończona", fg="green"))
            if result.get("estimated_max_gb", 0) > 0:
                click.echo(
                    f"  Maksymalnie Images+Build Cache: "
                    f"{result['estimated_max_gb']:.2f} GB"
                )
        else:
            click.echo(click.style("Zakończono czyszczenie Dockera", fg="green"))
            click.echo(f"  Zwolniono: {result.get('space_freed_gb', 0):.2f} GB")
    else:
        click.echo(click.style(f"Błąd: {_error_message(result)}", fg="red"))

    network_result = result.get("network_cleanup")
    if network_result:
        _display_docker_network_result(
            network_result,
            dry_run=dry_run,
            title="Docker — osierocone sieci znalezione przy czyszczeniu",
        )


def _cleanup_docker_containers(scanner, json_output: bool, dry_run: bool) -> None:
    """Prune stopped Docker containers only."""
    result = ServiceCleaner(scanner).cleanup_docker_containers(dry_run=dry_run)

    if json_output:
        import json

        click.echo(json.dumps(result, indent=2, default=str))
        return

    click.echo(
        click.style(
            "Docker — zatrzymane kontenery (uruchomione i wolumeny zostają)",
            fg="yellow",
        )
    )
    click.echo(f"  Komenda: {result.get('command')}")
    if dry_run:
        click.echo(click.style("[TRYB DRY-RUN] - brak faktycznych zmian", fg="cyan"))

    if result.get("success"):
        if dry_run:
            click.echo(click.style("Symulacja zakończona", fg="green"))
            if result.get("estimated_max_gb", 0) > 0:
                click.echo(
                    f"  Maksymalnie Containers reclaimable: "
                    f"{result['estimated_max_gb']:.2f} GB"
                )
        else:
            click.echo(click.style("Zakończono czyszczenie kontenerów", fg="green"))
            click.echo(f"  Zwolniono: {result.get('space_freed_gb', 0):.2f} GB")
    else:
        click.echo(click.style(f"Błąd: {_error_message(result)}", fg="red"))


def _cleanup_docker_old_unused(
    scanner, days: int, json_output: bool, dry_run: bool
) -> None:
    """Prune unused Docker images (and old build cache) older than N days."""
    cleaner = ServiceCleaner(scanner)
    try:
        result = cleaner.cleanup_docker_old_unused(
            days=days,
            dry_run=dry_run,
            include_networks=True,
        )
    except ValueError as exc:
        click.echo(click.style(f"Błąd: {exc}", fg="red"))
        return

    if json_output:
        import json

        click.echo(json.dumps(result, indent=2, default=str))
        return

    click.echo(
        click.style(
            f"Docker — nieużywane obrazy starsze niż {days} dni",
            fg="yellow",
        )
    )
    click.echo(f"  Komenda: {result.get('command')}")
    if dry_run:
        click.echo(click.style("[TRYB DRY-RUN] - brak faktycznych zmian", fg="cyan"))

    if result.get("success"):
        if dry_run:
            click.echo(click.style("Symulacja zakończona", fg="green"))
            if result.get("output"):
                for line in str(result["output"]).splitlines():
                    click.echo(f"  {line}")
            if result.get("estimated_max_gb", 0) > 0:
                click.echo(
                    f"  Szacowane maksimum (Images+Build Cache reclaimable): "
                    f"{result['estimated_max_gb']:.2f} GB "
                    f"(filtr until zwykle usunie mniej)"
                )
        else:
            click.echo(click.style("Zakończono czyszczenie docker-old", fg="green"))
            if result.get("space_freed_gb", 0) > 0:
                click.echo(f"  Zwolniono: {result['space_freed_gb']:.2f} GB")
            elif result.get("output"):
                click.echo(f"  {result['output'].strip()[:500]}")
    else:
        click.echo(click.style(f"Błąd: {_error_message(result)}", fg="red"))
        if result.get("output"):
            click.echo(f"Output: {result['output']}")

    network_result = result.get("network_cleanup")
    if network_result:
        _display_docker_network_result(
            network_result,
            dry_run=dry_run,
            title="Docker — osierocone sieci znalezione przy czyszczeniu",
        )


def _display_docker_network_result(
    result: dict,
    *,
    dry_run: bool,
    title: str = "Docker — osierocone sieci",
) -> None:
    """Render a standalone or attached orphan-network cleanup result."""
    days = int(result.get("min_age_days") or 0)
    age_text = "bez limitu wieku" if days == 0 else f"starsze niż {days} dni"
    click.echo(click.style(f"{title} ({age_text})", fg="yellow"))
    candidates = result.get("candidates") or []
    if candidates:
        click.echo(f"  Kandydaci: {len(candidates)}")
        for network in candidates:
            subnets = ", ".join(network.get("subnets") or [])
            subnet_text = f", podsieć {subnets}" if subnets else ""
            click.echo(
                f"    • {network['name']} ({network['short_id']}{subnet_text}, "
                f"wiek {network['age_days']:.1f} dni)"
            )
    else:
        click.echo("  Brak osieroconych sieci spełniających kryteria.")

    if dry_run:
        click.echo(click.style("[TRYB DRY-RUN] - brak faktycznych zmian", fg="cyan"))
        click.echo("  Test puli adresowej pominięty, ponieważ tworzyłby sieć testową.")
        return

    removed = result.get("removed") or []
    failed = result.get("failed") or []
    click.echo(f"  Usunięto: {len(removed)}")
    for network in removed:
        click.echo(f"    ✓ {network['name']}")
    for network in failed:
        click.echo(
            click.style(
                f"    Błąd {network['name']}: {network.get('error') or 'nieznany'}",
                fg="red",
            )
        )

    probe = result.get("pool_probe") or {}
    if probe.get("available") is True:
        click.echo(
            click.style(
                "  Pula adresowa: dostępna (test create/remove PASS)", fg="green"
            )
        )
    elif probe.get("available") is False:
        click.echo(
            click.style(
                f"  Pula adresowa nadal niedostępna: "
                f"{probe.get('error') or result.get('error') or 'nieznany błąd'}",
                fg="red",
            )
        )


def _cleanup_docker_networks(
    scanner, days: int, json_output: bool, dry_run: bool
) -> None:
    """Usuń sieci Docker bez endpointów i potwierdź dostępność puli."""
    cleaner = ServiceCleaner(scanner)
    try:
        result = cleaner.cleanup_docker_networks(days=days, dry_run=dry_run)
    except ValueError as exc:
        click.echo(click.style(f"Błąd: {exc}", fg="red"))
        return

    if json_output:
        import json

        click.echo(json.dumps(result, indent=2, default=str))
        return

    _display_docker_network_result(result, dry_run=dry_run)


def _shorten_path(path: object) -> str:
    """Shorten a host path for table display (home dir becomes ~)."""
    if not path:
        return "—"
    from pathlib import Path

    text = str(path)
    home = str(Path.home())
    if text.startswith(home):
        return "~" + text[len(home) :]
    return text


def _display_stale_docker_candidates(candidates: list[dict], days: int) -> None:
    """Render repository evidence used to protect or select Docker services."""
    if not candidates:
        click.echo(
            click.style(
                f"Docker — usługi z repozytoriów nieaktywnych od {days}+ dni",
                fg="yellow",
            )
        )
        click.echo("  Brak usług spełniających wszystkie bezpieczne kryteria.")
        return

    from rich.console import Console
    from rich.table import Table

    # Nie-TTY (pipe, logi, testy) dostaje szeroką tabelę bez ucinania kolumn.
    console = Console()
    if not console.is_terminal:
        console = Console(width=200)

    table = Table(
        title=f"Docker — usługi z repozytoriów nieaktywnych od {days}+ dni",
        title_style="yellow",
        header_style="bold cyan",
        show_lines=False,
    )
    table.add_column("#", justify="right", style="bold")
    table.add_column("Usługa")
    table.add_column("ID")
    table.add_column("Stan")
    table.add_column("Restart")
    table.add_column("Nieakt. [dni]", justify="right")
    table.add_column("CPU", justify="right")
    table.add_column("RAM", justify="right")
    table.add_column("Dysk*", justify="right")
    table.add_column("Helpery", justify="right")
    table.add_column("Repozytorium", overflow="fold")

    for index, candidate in enumerate(candidates, 1):
        resources = candidate.get("resources") or {}
        helpers = len(candidate.get("docker_exec_helpers") or [])
        cpu = resources.get("cpu_percent")
        memory = resources.get("memory_bytes")
        disk = resources.get("disk_reclaimable_bytes")
        inactivity = candidate.get("inactivity_days")
        table.add_row(
            str(index),
            str(candidate.get("name") or "?"),
            str(candidate.get("short_id") or ""),
            str(candidate.get("status") or "?"),
            str(candidate.get("restart_policy") or "?"),
            f"{inactivity:.1f}" if isinstance(inactivity, (int, float)) else "—",
            f"{cpu:.2f}%" if isinstance(cpu, (int, float)) else "—",
            _format_bytes(memory) if isinstance(memory, (int, float)) else "—",
            _format_bytes(disk) if isinstance(disk, (int, float)) else "—",
            str(helpers),
            _shorten_path(candidate.get("repository")),
        )

    console.print(table)
    click.echo(
        "  * Dysk = warstwa zapisu + obraz, jeśli niewspółdzielony; "
        "odzyskiwalny dopiero po usunięciu kontenera."
    )


def _display_savings_summary(savings: dict | None) -> None:
    """Show the aggregate resources freed by stopping/removing candidates."""
    if not savings:
        return
    running = savings.get("running_candidates") or 0
    memory = savings.get("memory_bytes")
    cpu = savings.get("cpu_percent")
    disk = savings.get("disk_bytes")
    parts = []
    if isinstance(memory, (int, float)) and memory:
        parts.append(f"RAM {_format_bytes(memory)}")
    if isinstance(cpu, (int, float)) and cpu:
        parts.append(f"CPU ~{cpu:.1f}%")
    if parts:
        click.echo(
            click.style(
                f"  Szacunek: zatrzymanie {running} usług zwolni "
                + ", ".join(parts)
                + ".",
                fg="green",
            )
        )
    if isinstance(disk, (int, float)) and disk:
        click.echo(
            click.style(
                f"  Szacunek: usunięcie odzyska dodatkowo {_format_bytes(disk)} dysku.",
                fg="green",
            )
        )


def _cleanup_docker_stale_services(
    days: int,
    json_output: bool,
    dry_run: bool,
    list_only: bool,
    *,
    exclude_services: Sequence[str] = (),
) -> None:
    """Interactively disable autostart and optionally stop exact candidates."""
    import json

    def _emit_error(exc: Exception) -> None:
        if json_output:
            click.echo(json.dumps({"success": False, "error": str(exc)}))
        else:
            click.echo(click.style(f"Błąd: {exc}", fg="red"))

    try:
        normalized_excludes = tuple(
            normalize_service_pin_name(token)
            for item in exclude_services
            for token in str(item).split(",")
            if token.strip()
        )
        pinned_names = StaleServicePins().names()
    except (StaleServicePinError, ValueError) as exc:
        _emit_error(exc)
        return

    optimizer = DockerStartupOptimizer()
    try:
        scan = optimizer.scan(min_inactive_days=days)
    except (RuntimeError, ValueError) as exc:
        _emit_error(exc)
        return

    eligible, protected = filter_stale_service_candidates(
        scan["candidates"],
        pinned_names=pinned_names,
        exclude_names=normalized_excludes,
    )
    scan["candidates"] = eligible
    scan["pinned_services"] = protected

    if json_output:
        click.echo(json.dumps(scan, indent=2, default=str))
        return

    candidates = eligible
    _display_stale_docker_candidates(candidates, days)
    if protected:
        click.echo(click.style("  Chronione przypięciem/wykluczeniem:", fg="green"))
        for candidate in protected:
            click.echo(
                f"    • {candidate['name']} ({candidate.get('short_id', '?')}) — "
                f"{candidate['protection_reason']}"
            )
    click.echo(f"  Helpery docker exec w systemie: {scan['docker_exec_helper_count']}")
    _display_savings_summary(scan.get("potential_savings"))
    if not candidates:
        return
    if dry_run or list_only:
        mode = "DRY-RUN" if dry_run else "LISTA"
        click.echo(click.style(f"[TRYB {mode}] - brak zmian w Dockerze", fg="cyan"))
        return

    raw_selection = click.prompt(
        "Wybierz numery usług (np. 1,3-5 lub all; 0 pomija)",
        default="0",
        show_default=True,
        value_proc=lambda value: _clean_terminal_input(value).strip(),
    )
    if raw_selection.lower() == "all":
        selected_numbers = set(range(1, len(candidates) + 1))
    else:
        selected_numbers = _parse_numeric_range_set(raw_selection)
        selected_numbers = {
            number for number in selected_numbers if 1 <= number <= len(candidates)
        }
    if not selected_numbers:
        click.echo(click.style("Pominięto usługi Docker.", fg="yellow"))
        return

    selected = [candidates[number - 1] for number in sorted(selected_numbers)]
    click.echo("Wybrane usługi:")
    for candidate in selected:
        click.echo(f"  • {candidate['name']} ({candidate['short_id']})")
    if not click.confirm(
        "Wyłączyć ich autostart (ustawić restart=no)?",
        default=False,
    ):
        click.echo(click.style("Pominięto zmiany Dockera.", fg="yellow"))
        return
    stop_running = click.confirm(
        "Zatrzymać teraz wybrane aktywne usługi?",
        default=False,
    )
    remove_containers = click.confirm(
        "Usunąć wybrane kontenery (docker rm)? "
        "Kontenery nadal działające zostaną pominięte.",
        default=False,
    )
    remove_images = remove_containers and click.confirm(
        "Usunąć też obrazy niewspółdzielone z innymi kontenerami (docker rmi)?",
        default=False,
    )
    result = optimizer.optimize(
        [candidate["id"] for candidate in selected],
        min_inactive_days=days,
        apply=True,
        stop_running=stop_running,
        remove_containers=remove_containers,
        remove_images=remove_images,
    )
    for changed in result["changed"]:
        state = changed.get("status") or "nieznany"
        click.echo(
            click.style(f"  ✓ {changed['name']}: restart=no, stan={state}", fg="green")
        )
        if changed.get("remove_error"):
            click.echo(
                click.style(
                    f"    pominięto usunięcie: {changed['remove_error']}",
                    fg="yellow",
                )
            )
        if changed.get("image_removed"):
            click.echo(click.style("    obraz usunięty (docker rmi)", fg="green"))
        elif changed.get("image_error"):
            click.echo(
                click.style(
                    f"    obraz zachowany: {changed['image_error']}", fg="yellow"
                )
            )
    for failed in result["failed"]:
        click.echo(
            click.style(
                f"  Błąd {failed.get('name') or failed['id'][:12]}: "
                f"{failed.get('error') or 'nieznany błąd'}",
                fg="red",
            )
        )
    if result["success"]:
        click.echo(click.style("Optymalizacja usług Docker zakończona.", fg="green"))


def _display_orphaned_candidates(scan: dict) -> list[tuple[str, dict]]:
    """Render one exact selection list for Docker and process-tree candidates."""
    click.echo(click.style("Osierocone obciążenia projektów", fg="yellow"))
    combined: list[tuple[str, dict]] = []
    for candidate in scan["docker_candidates"]:
        combined.append(("docker", candidate))
        click.echo(
            f"  [{len(combined)}] Docker {candidate['name']} "
            f"({candidate['short_id']}) — {candidate['age_days']:.1f} dni, "
            f"restart={candidate['restart_policy']}, stan={candidate['status']}"
        )
        click.echo(f"      brak katalogu: {candidate['working_dir']}")
    for candidate in scan["process_candidates"]:
        combined.append(("process", candidate))
        ports = ",".join(str(port) for port in candidate["listen_ports"]) or "brak"
        click.echo(
            f"  [{len(combined)}] Proces {candidate['reason']} PID "
            f"{candidate['root_pid']} — {candidate['age_hours']:.1f} h, "
            f"procesy={candidate['process_count']}, RAM={candidate['memory_mb']:.1f} MB"
        )
        click.echo(
            f"      porty={ports}, aktywne połączenia="
            f"{candidate['established_connections']}"
        )
    pinned = scan.get("pinned_docker", [])
    if pinned:
        click.echo(click.style("  Chronione trwałym przypięciem:", fg="green"))
        for candidate in pinned:
            click.echo(
                f"    • Docker {candidate['name']} ({candidate['short_id']}) — "
                f"{candidate['working_dir']}"
            )
    if not combined:
        click.echo("  Brak obciążeń kwalifikujących się do czyszczenia.")
    return combined


def _manage_orphan_pins(
    *,
    pin_path: str | None,
    unpin_path: str | None,
    list_pins: bool,
    json_output: bool,
) -> None:
    """Manage persistent protection without touching Docker or processes."""
    import json

    store = OrphanProjectPins()
    try:
        action = "list"
        changed = False
        if pin_path is not None:
            action = "pin"
            _, changed = store.pin(pin_path)
        elif unpin_path is not None:
            action = "unpin"
            changed = store.unpin(unpin_path)
        records = store.list()
    except (OrphanProjectPinError, ValueError) as exc:
        if json_output:
            click.echo(json.dumps({"success": False, "error": str(exc)}))
        else:
            click.echo(click.style(f"Błąd: {exc}", fg="red"))
        return
    result = {
        "success": True,
        "action": action,
        "changed": changed,
        "config_path": str(store.path),
        "pins": records,
    }
    if json_output:
        click.echo(json.dumps(result, indent=2))
        return
    if action == "pin":
        message = (
            "Dodano trwałe przypięcie." if changed else "Ścieżka była już przypięta."
        )
        click.echo(click.style(message, fg="green"))
    elif action == "unpin":
        message = "Usunięto przypięcie." if changed else "Ścieżka nie była przypięta."
        click.echo(click.style(message, fg="green" if changed else "yellow"))
    click.echo(f"Plik konfiguracji: {store.path}")
    if records:
        click.echo("Chronione katalogi projektów Compose:")
        for record in records:
            click.echo(f"  • {record['path']} (od {record['created_at']})")
    else:
        click.echo("Brak trwałych przypięć.")


def _manage_service_pins(
    *,
    pin_name: str | None,
    unpin_name: str | None,
    list_pins: bool,
    json_output: bool,
) -> None:
    """Manage persistent stale-service protection without touching Docker."""
    import json

    store = StaleServicePins()
    try:
        action = "list"
        changed = False
        if pin_name is not None:
            action = "pin"
            _, changed = store.pin(pin_name)
        elif unpin_name is not None:
            action = "unpin"
            changed = store.unpin(unpin_name)
        records = store.list()
    except (StaleServicePinError, ValueError) as exc:
        if json_output:
            click.echo(json.dumps({"success": False, "error": str(exc)}))
        else:
            click.echo(click.style(f"Błąd: {exc}", fg="red"))
        return
    result = {
        "success": True,
        "action": action,
        "changed": changed,
        "config_path": str(store.path),
        "pins": records,
    }
    if json_output:
        click.echo(json.dumps(result, indent=2))
        return
    if action == "pin":
        message = (
            "Dodano trwałe przypięcie usługi." if changed else "Usługa była już przypięta."
        )
        click.echo(click.style(message, fg="green"))
    elif action == "unpin":
        message = "Usunięto przypięcie usługi." if changed else "Usługa nie była przypięta."
        click.echo(click.style(message, fg="green" if changed else "yellow"))
    click.echo(f"Plik konfiguracji: {store.path}")
    if records:
        click.echo("Chronione usługi Docker:")
        for record in records:
            click.echo(f"  • {record['name']} (od {record['created_at']})")
    else:
        click.echo("Brak trwałych przypięć usług.")


def _cleanup_orphaned_projects(
    days: int,
    process_hours: float,
    json_output: bool,
    dry_run: bool,
    list_only: bool,
) -> None:
    """Interactively clean exact missing-project containers and process trees."""
    cleaner = OrphanedWorkloadCleaner()
    try:
        scan = cleaner.scan(
            min_age_days=days,
            min_process_hours=process_hours,
        )
    except (RuntimeError, ValueError) as exc:
        if json_output:
            import json

            click.echo(json.dumps({"success": False, "error": str(exc)}))
        else:
            click.echo(click.style(f"Błąd: {exc}", fg="red"))
        return

    if json_output:
        import json

        click.echo(json.dumps(scan, indent=2, default=str))
        return

    combined = _display_orphaned_candidates(scan)
    if not combined:
        return
    if dry_run or list_only:
        mode = "DRY-RUN" if dry_run else "LISTA"
        click.echo(
            click.style(
                f"[TRYB {mode}] - brak zmian w Dockerze i procesach",
                fg="cyan",
            )
        )
        return

    raw_selection = click.prompt(
        "Wybierz numery obciążeń (np. 1,3-5 lub all; 0 pomija)",
        default="0",
        show_default=True,
        value_proc=lambda value: _clean_terminal_input(value).strip(),
    )
    if raw_selection.lower() == "all":
        selected_numbers = set(range(1, len(combined) + 1))
    else:
        selected_numbers = {
            number
            for number in _parse_numeric_range_set(raw_selection)
            if 1 <= number <= len(combined)
        }
    if not selected_numbers:
        click.echo(click.style("Pominięto osierocone obciążenia.", fg="yellow"))
        return

    selected = [combined[number - 1] for number in sorted(selected_numbers)]
    docker_selected = [item for kind, item in selected if kind == "docker"]
    process_selected = [item for kind, item in selected if kind == "process"]
    if docker_selected and not click.confirm(
        "Wyłączyć autostart i zatrzymać wybrane kontenery (bez usuwania danych)?",
        default=False,
    ):
        docker_selected = []
    force_processes = False
    if process_selected and not click.confirm(
        "Zakończyć łagodnie wybrane drzewa procesów?",
        default=False,
    ):
        process_selected = []
    elif process_selected:
        force_processes = click.confirm(
            "Wymusić zakończenie procesów, które nie wyjdą łagodnie?",
            default=False,
        )
    if not docker_selected and not process_selected:
        click.echo(click.style("Nie wykonano zmian.", fg="yellow"))
        return

    result = cleaner.cleanup(
        docker_ids=[item["id"] for item in docker_selected],
        process_identities=[
            (item["root_pid"], item["create_time"]) for item in process_selected
        ],
        min_age_days=days,
        min_process_hours=process_hours,
        apply=True,
        force_processes=force_processes,
    )
    for changed in result["docker_changed"]:
        click.echo(
            click.style(
                f"  ✓ Docker {changed['name']}: restart=no, stan={changed['status']}",
                fg="green",
            )
        )
    for changed in result["processes_changed"]:
        click.echo(
            click.style(
                f"  ✓ Proces PID {changed['root_pid']}: zakończono "
                f"{len(changed['target_pids'])} procesów",
                fg="green",
            )
        )
    for failed in result["failed"]:
        target = failed.get("name") or failed.get("root_pid") or failed.get("id")
        message = failed.get("error") or "; ".join(failed.get("errors") or ())
        click.echo(click.style(f"  Błąd {target}: {message}", fg="red"))
    if result["success"]:
        click.echo(
            click.style(
                "Czyszczenie osieroconych obciążeń zakończone; dane zachowano.",
                fg="green",
            )
        )


def _cleanup_ollama_old_unused(
    scanner, days: int, json_output: bool, dry_run: bool
) -> None:
    """Remove Ollama models not modified for more than N days."""
    cleaner = ServiceCleaner(scanner)
    try:
        result = cleaner.cleanup_ollama_old_unused(days=days, dry_run=dry_run)
    except ValueError as exc:
        click.echo(click.style(f"Błąd: {exc}", fg="red"))
        return

    if json_output:
        import json

        click.echo(json.dumps(result, indent=2, default=str))
        return

    click.echo(
        click.style(
            f"Ollama — modele niezmieniane od {days}+ dni",
            fg="yellow",
        )
    )
    if result.get("command"):
        click.echo(f"  Komenda: {result['command']}")
    if dry_run:
        click.echo(click.style("[TRYB DRY-RUN] - brak faktycznych zmian", fg="cyan"))

    if result.get("success"):
        if dry_run:
            click.echo(click.style("Symulacja zakończona", fg="green"))
            if result.get("output"):
                for line in str(result["output"]).splitlines():
                    click.echo(f"  {line}")
            if result.get("estimated_max_gb", 0) > 0:
                click.echo(
                    f"  Szacowane zwolnienie: {result['estimated_max_gb']:.2f} GB"
                )
            if result.get("skipped_running"):
                click.echo(
                    "  Pominięto uruchomione: " + ", ".join(result["skipped_running"])
                )
        else:
            click.echo(click.style("Zakończono czyszczenie ollama-old", fg="green"))
            if result.get("space_freed_gb", 0) > 0:
                click.echo(f"  Zwolniono: {result['space_freed_gb']:.2f} GB")
            if result.get("output"):
                click.echo(f"  {result['output'].strip()[:500]}")
    else:
        click.echo(click.style(f"Błąd: {_error_message(result)}", fg="red"))
        if result.get("output"):
            click.echo(f"Output: {result['output']}")


# ── Interactive cleanup orchestration ─────────────────────────────────────


def _size_str(svc: dict) -> str:
    if (svc.get("details") or {}).get("size_unknown"):
        return "rozmiar nieznany"
    return (
        f"{svc['size_gb']:.2f} GB"
        if svc["size_gb"] >= 1
        else f"{svc['size_mb']:.0f} MB"
    )


def _select_safe_services(safe_services: list) -> tuple[str, list]:
    """Choose bulk-safe cleanup, full individual selection, or no cleanup."""
    click.echo(click.style("Bezpieczne do wyczyszczenia:", fg="green"))
    for svc in safe_services:
        suffix = (
            " (prune nieużywanych — odzysk znany po wykonaniu)"
            if svc.get("reclaim") == PRUNE_UNREFERENCED
            else ""
        )
        click.echo(f"  • {svc['name']}: {_size_str(svc)}{suffix}")
    # Only data the command actually removes is a reclaim promise.
    safe_total = sum(
        s["size_gb"] for s in safe_services if s.get("reclaim", "full") == "full"
    )
    has_prune = any(s.get("reclaim") == PRUNE_UNREFERENCED for s in safe_services)

    click.echo()
    click.echo("Co wyczyścić?")
    click.echo(
        f"  [1] Wszystkie bezpieczne (zwolni do {safe_total:.2f} GB"
        + (" + prune nieużywanych pakietów)" if has_prune else ")")
    )
    click.echo("  [2] Wybierz pojedyncze spośród wszystkich usług")
    click.echo("  [0] Nic — pomiń")
    choice = click.prompt(
        "Wybór",
        type=click.Choice(["0", "1", "2"]),
        default="1",
        show_choices=False,
        value_proc=lambda value: _clean_terminal_input(value).strip(),
    )

    if choice == "0":
        return "none", []
    if choice == "1":
        return "safe", safe_services
    return "individual", []


def _selection_description(svc: dict) -> str:
    risk = svc.get("risk_level", "review")
    labels = {
        "safe": "bezpieczne cache",
        "review": "do rozważenia",
        "dangerous": "CHRONIONE/mieszane",
    }
    description = labels.get(risk, "do rozważenia")
    if risk == "dangerous" and svc["service_type"] == "docker":
        reclaimable = svc.get("details", {}).get("usage", {}).get("Build Cache", {})
        reclaimable_gb = float(reclaimable.get("reclaimable_gb", 0))
        if reclaimable_gb:
            description += (
                f"; Docker raportuje {reclaimable_gb:.2f} GB odzyskiwalnego "
                "cache buildów, filtr >7 dni zwykle usunie mniej"
            )
    return description


def _parse_selection(raw: str, count: int) -> set[int]:
    """Parse '1,3,7-9', 'all' or 'none' into 0-based indexes."""
    tokens = raw.strip().lower().replace(" ", "")
    if tokens in ("", "none", "0"):
        return set()
    if tokens == "all":
        return set(range(count))
    selected = set()
    for part in tokens.split(","):
        if not part:
            continue
        bounds = part.split("-", 1)
        try:
            if len(bounds) == 2:
                numbers = range(int(bounds[0]), int(bounds[1]) + 1)
            else:
                numbers = (int(bounds[0]),)
        except ValueError:
            continue
        for number in numbers:
            if 1 <= number <= count:
                selected.add(number - 1)
    return selected


def _select_individual_services(services: list) -> list:
    """Offer every scanned, executable entry in its displayed order."""
    click.echo(
        click.style(
            "Wybierz usługi do wyczyszczenia:",
            fg="cyan",
        )
    )
    executable = []
    for svc in services:
        label = f"{svc['name']} ({_size_str(svc)}) [{_selection_description(svc)}]"
        if not svc.get("can_cleanup") or not svc.get("cleanup_command", "").strip():
            click.echo(f"  {label} — brak bezpiecznej operacji zbiorczej")
            preview = svc.get("preview_command")
            if preview:
                click.echo(f"    Podgląd: {preview}")
            continue
        executable.append(svc)
        click.echo(f"  [{len(executable)}] {label}")
    if not executable:
        return []
    raw = click.prompt(
        "Numery do wyczyszczenia (np. 1,3,7-9; all = wszystkie; none = żadne)",
        default="none",
        show_default=True,
        value_proc=lambda value: _clean_terminal_input(value).strip(),
    )
    return [executable[i] for i in sorted(_parse_selection(raw, len(executable)))]


def _execute_individual_cleanup(
    services: list, scanner, dry_run: bool = False
) -> float:
    """Execute hand-picked entries with an extra gate for protected data."""
    total_freed = 0.0
    for svc in services:
        risk = svc.get("risk_level", "review")
        if risk == "dangerous" and not dry_run:
            click.echo(
                click.style(
                    f"⚠️  {svc['name']} zawiera dane chronione lub mieszane. "
                    "Operacji nie da się automatycznie cofnąć.",
                    fg="red",
                    bold=True,
                )
            )
            if not click.confirm(
                f"Potwierdź wykonanie dokładnie dla: {svc['name']}",
                default=False,
            ):
                click.echo(f"  Pominięto {svc['name']}.")
                continue

        click.echo(f"Czyszczenie {svc['name']}...")
        result = _execute_planned_cleanup(scanner, svc, dry_run=dry_run)
        if dry_run:
            _display_dry_run_result(result)
        elif result["success"]:
            freed = float(result.get("space_freed_gb", 0))
            total_freed += freed
            click.echo(click.style(f"  Zwolniono {freed:.2f} GB", fg="green"))
        else:
            click.echo(click.style(f"  Błąd: {_error_message(result)}", fg="red"))
        network_result = result.get("network_cleanup")
        if network_result:
            _display_docker_network_result(
                network_result,
                dry_run=dry_run,
                title="  Docker — osierocone sieci",
            )
    return total_freed


def _run_interactive_cleanup(
    plan: dict,
    list_only: bool,
    scanner,
    dry_run: bool = False,
    *,
    service_plan: ServiceCleanupPlan | None = None,
) -> None:
    """Offer interactive safe cleanup and display unsafe services."""
    if not list_only and plan["services"]:
        if dry_run:
            click.echo(
                click.style(
                    "Tryb symulacji (--dry-run): wybrane pozycje nie zostaną usunięte.",
                    fg="cyan",
                    bold=True,
                )
            )
        if plan["safe_to_cleanup"]:
            mode, selected = _select_safe_services(plan["safe_to_cleanup"])
        else:
            mode, selected = "individual", []
        if mode == "individual":
            selected = _select_individual_services(plan["services"])
            if selected:
                _execute_individual_cleanup(selected, scanner, dry_run=dry_run)
            else:
                click.echo(click.style("Pominięto czyszczenie.", fg="yellow"))
            return
        if selected:
            _execute_safe_cleanup(
                selected,
                scanner,
                dry_run=dry_run,
                service_plan=service_plan,
            )
            if not dry_run:
                click.echo()
                click.echo(
                    click.style(
                        "Uwaga: listy poniżej pochodzą ze skanu sprzed czyszczenia — "
                        "uruchom ponownie `fixos cleanup --list`, by zobaczyć aktualny stan.",
                        fg="cyan",
                    )
                )
        elif mode == "none":
            click.echo(click.style("Pominięto czyszczenie.", fg="yellow"))
    if plan["requires_review"] and not list_only:
        _display_unsafe_services(plan["requires_review"])
    if plan.get("dangerous") and not list_only:
        _display_dangerous_services(plan["dangerous"])


def _execute_yes_cleanup(
    plan: dict,
    scanner,
    dry_run: bool = False,
    *,
    service_plan: ServiceCleanupPlan | None = None,
) -> None:
    """Execute the whole safe plan without prompting (--yes)."""
    safe = plan["safe_to_cleanup"]
    if not safe:
        click.echo(
            click.style(
                "Brak bezpiecznych pozycji do automatycznego czyszczenia.",
                fg="yellow",
            )
        )
    else:
        if dry_run:
            click.echo(
                click.style(
                    "Tryb symulacji (--dry-run): wybrane pozycje nie zostaną usunięte.",
                    fg="cyan",
                    bold=True,
                )
            )
        _execute_safe_cleanup(
            safe,
            scanner,
            dry_run=dry_run,
            service_plan=service_plan,
        )
        if not dry_run:
            click.echo()
            click.echo(
                click.style(
                    "Uwaga: listy poniżej pochodzą ze skanu sprzed czyszczenia — "
                    "uruchom ponownie `fixos cleanup --list`, by zobaczyć aktualny stan.",
                    fg="cyan",
                )
            )
    if plan["requires_review"]:
        _display_unsafe_services(plan["requires_review"])
    if plan.get("dangerous"):
        _display_dangerous_services(plan["dangerous"])


DEFAULT_FREE_TARGET_BUDGET_SECONDS = 90.0


def _run_free_target_mode(
    goal_gb: float | None,
    threshold_mb: int,
    json_output: bool,
    dry_run: bool,
    days: float | None,
    *,
    yes: bool = False,
    privileged: bool | None = None,
    budget_seconds: float | None = None,
) -> None:
    """Reclaim disk space in a bounded ladder until ``goal_gb`` is free."""
    import fixos.cli._cleanup_free_target as _free_target
    from fixos.cli._cleanup_free_target import DEFAULT_DOCKER_IMAGE_MIN_DAYS
    from fixos.diagnostics.quick_snapshot import (
        tmp_inode_pressure_percent,
        tmp_retention_days_for_inode_percent,
    )

    if goal_gb is None or goal_gb <= 0:
        goal_gb = _free_target.default_free_target_gb("/")

    effective_budget = float(
        DEFAULT_FREE_TARGET_BUDGET_SECONDS if budget_seconds is None else budget_seconds
    )
    deadline = time.monotonic() + max(0.0, effective_budget)

    def _remaining_budget() -> float:
        return max(0.0, deadline - time.monotonic())

    def _budget_exhausted(name: str) -> TierResult:
        return TierResult(
            name,
            attempted=False,
            skipped_reason=(
                f"przekroczono łączny budżet czasu drabiny ({effective_budget:g} s)"
            ),
        )

    def _budgeted_tier(name: str, action):
        def _tier() -> TierResult:
            if _remaining_budget() <= 0.0:
                return _budget_exhausted(name)
            return action()

        return _tier

    def _echo(message: str) -> None:
        if not json_output:
            click.echo(message)

    def _safe_service_caches() -> TierResult:
        rem = _remaining_budget()
        if rem <= 0.0:
            return _budget_exhausted("safe-service-caches")
        scan_timeout = min(float(_free_target.DEFAULT_SERVICE_SCAN_TIMEOUT_SECONDS), rem)
        scan_box: dict[str, object] = {}

        def _scan() -> None:
            try:
                scanner = ServiceDataScanner(threshold_mb=threshold_mb)
                scan_box["scanner"] = scanner
                scan_box["plan"] = scanner.get_cleanup_plan(selected_services=None)
            except Exception as exc:  # noqa: BLE001 - tier failure must not abort ladder
                scan_box["error"] = f"{type(exc).__name__}: {exc}"

        _echo(f"    Skanuję bezpieczne cache usług (limit {scan_timeout:g} s)…")
        scan_thread = threading.Thread(
            target=_scan, name="fixos-service-scan", daemon=True
        )
        scan_thread.start()
        scan_thread.join(scan_timeout)
        if scan_thread.is_alive():
            scanner = scan_box.get("scanner")
            try:
                plan = scanner.get_partial_cleanup_plan() if scanner else None
            except Exception as exc:  # noqa: BLE001 - tier failure must not abort ladder
                _echo(f"    Nie udało się ułożyć częściowego planu: {type(exc).__name__}: {exc}")
                plan = None
            if plan is None:
                return TierResult(
                    "safe-service-caches",
                    attempted=False,
                    skipped_reason=(
                        f"skan usług przekroczył limit {scan_timeout:g} s "
                        "bez częściowego wyniku"
                    ),
                )
            _execute_yes_cleanup(plan, scanner, dry_run=dry_run)
            return TierResult(
                "safe-service-caches",
                note=(
                    f"skan niepełny (limit {scan_timeout:g} s): "
                    "tylko usługi sprawdzone w tym czasie"
                ),
            )
        error = scan_box.get("error")
        if error is not None:
            return TierResult(
                "safe-service-caches",
                attempted=False,
                skipped_reason=str(error)[:200],
            )
        plan = scan_box.get("plan")
        scanner = scan_box.get("scanner")
        if plan is None or scanner is None:
            return TierResult(
                "safe-service-caches",
                attempted=False,
                skipped_reason="skan usług nie zwrócił planu",
            )
        _execute_yes_cleanup(plan, scanner, dry_run=dry_run)
        return TierResult("safe-service-caches")

    tmp_days = tmp_retention_days_for_inode_percent(tmp_inode_pressure_percent())
    tmp_tier = f"tmp-stale-{tmp_days:g}d" if tmp_days >= 1 else f"tmp-stale-{tmp_days * 24:g}h"

    def _stale_tmp() -> TierResult:
        _cleanup_tmp(
            json_output,
            dry_run,
            list_only=False,
            yes=True,
            days=tmp_days,
        )
        return TierResult(tmp_tier)

    def _stale_release_caches() -> TierResult:
        removable, protected = find_stale_release_caches()
        _echo(
            f"    Wydania i snapshoty: {len(protected)} starych katalogów zachowanych "
            "(dane wdrożeń i przywracania, nie cache)."
        )
        remove_release_caches(removable, dry_run=dry_run)
        return TierResult(
            "stale-release-caches",
            attempted=False,
            skipped_reason="wydania i snapshoty są zarządzane przez właściciela wdrożenia",
        )

    min_days = days if days is not None else DEFAULT_DOCKER_IMAGE_MIN_DAYS
    stale_days = max(1, int(days)) if days is not None else DEFAULT_STATE_OLD_DAYS

    def _stale_state_partitions() -> TierResult:
        rem = _remaining_budget()
        if rem <= 0.0:
            return _budget_exhausted(f"state-old-{stale_days}d")
        state_timeout = min(float(_free_target.DEFAULT_REPORT_SCAN_TIMEOUT_SECONDS), rem)
        _cleanup_state_old(
            json_output=False,
            dry_run=dry_run,
            list_only=False,
            yes=True,
            days=stale_days,
            stale_timeout=state_timeout,
        )
        return TierResult(f"state-old-{stale_days}d")

    def _unused_projects() -> TierResult:
        rem = _remaining_budget()
        if rem <= 0.0:
            return _budget_exhausted(f"projects-unused-{stale_days}d")
        project_timeout = min(float(_free_target.DEFAULT_REPORT_SCAN_TIMEOUT_SECONDS), rem)
        scan_err: list[Exception] = []

        def _scan_projects() -> None:
            try:
                _cleanup_projects_old(
                    json_output=False,
                    dry_run=dry_run,
                    list_only=False,
                    yes=True,
                    days=stale_days,
                )
            except Exception as exc:  # noqa: BLE001 - tier failure must not abort ladder
                scan_err.append(exc)

        scan_thread = threading.Thread(
            target=_scan_projects, name="fixos-projects-scan", daemon=True
        )
        scan_thread.start()
        scan_thread.join(project_timeout)
        if scan_thread.is_alive():
            return TierResult(
                f"projects-unused-{stale_days}d",
                attempted=False,
                skipped_reason=f"skan projektów przekroczył limit {project_timeout:g} s",
            )
        if scan_err:
            return TierResult(
                f"projects-unused-{stale_days}d",
                attempted=False,
                skipped_reason=f"{type(scan_err[0]).__name__}: {scan_err[0]}"[:200],
            )
        return TierResult(f"projects-unused-{stale_days}d")

    tiers = [
        _budgeted_tier(tmp_tier, _stale_tmp),
        _budgeted_tier(
            "docker-dangling",
            lambda: docker_prune_dangling(dry_run=dry_run),
        ),
        _budgeted_tier(
            "docker-ephemeral-images",
            lambda: docker_remove_ephemeral_unused_images(dry_run=dry_run),
        ),
        _budgeted_tier(
            "docker-buildcache",
            lambda: docker_buildcache_tier(timeout=_remaining_budget(), dry_run=dry_run),
        ),
        _budgeted_tier(
            "docker-unused-images",
            lambda: docker_remove_unused_old_images(min_days=min_days, dry_run=dry_run),
        ),
        _budgeted_tier("stale-release-caches", _stale_release_caches),
    ]
    passwordless_sudo = _free_target.sudo_noninteractive_available() if (privileged is True or (privileged is None and yes)) else False
    include_privileged = privileged is True or (privileged is None and yes and passwordless_sudo)
    if include_privileged:
        interactive = (not yes) and (not passwordless_sudo)
        tiers.extend(
            [
                _budgeted_tier(
                    "journal-vacuum",
                    lambda: _free_target.journal_vacuum_tier(
                        dry_run=dry_run, interactive=interactive
                    ),
                ),
                _budgeted_tier(
                    "snap-old",
                    lambda: _free_target.snap_old_tier(
                        dry_run=dry_run, interactive=interactive
                    ),
                ),
                _budgeted_tier(
                    "syslog-rotations",
                    lambda: _free_target.syslog_rotations_tier(
                        dry_run=dry_run, interactive=interactive
                    ),
                ),
            ]
        )
    tiers.extend(
        [
            _budgeted_tier(f"state-old-{stale_days}d", _stale_state_partitions),
            _budgeted_tier("safe-service-caches", _safe_service_caches),
            _budgeted_tier(f"projects-unused-{stale_days}d", _unused_projects),
        ]
    )
    _echo(
        click.style(
            f"Cel: {goal_gb:.1f} GB wolnego miejsca — schodzę po bezpiecznych szczeblach.",
            fg="cyan",
            bold=True,
        )
    )
    # The reused CLI tiers print their own diagnostics and previews.
    # Keep stdout reserved for the aggregated report in JSON mode.
    diagnostics = redirect_stdout(sys.stderr) if json_output else nullcontext()
    with diagnostics:
        report = run_free_target_ladder(
            goal_gb,
            tiers=tiers,
            echo=_echo,
            dry_run=dry_run,
        )
        free_space_change = (report.ended_free_bytes - report.started_free_bytes) / 1024**3
        _echo("")
        if report.goal_reached:
            _echo(
                click.style(
                    f"Cel osiągnięty: {report.ended_free_bytes / 1024**3:.1f} GB wolnego "
                    f"(zmiana wolnego miejsca {free_space_change:+.2f} GB).",
                    fg="green",
                    bold=True,
                )
            )
        else:
            _echo(
                click.style(
                    f"Zmiana wolnego miejsca {free_space_change:+.2f} GB, teraz wolne "
                    f"{report.ended_free_bytes / 1024**3:.1f} GB — cel nieosiągnięty.",
                    fg="yellow",
                    bold=True,
                )
            )
            attempted_priv = {
                tier.name
                for tier in report.tiers
                if tier.name in {"journal-vacuum", "snap-old", "syslog-rotations"}
                and tier.attempted
            }
            if attempted_priv:
                print_privileged_hints(goal_gb, report, attempted_priv)
            else:
                print_privileged_hints(goal_gb, report)
    if json_output:
        import json

        click.echo(
            json.dumps(
                {
                    "goal_gb": goal_gb,
                    "budget_seconds": effective_budget,
                    "goal_reached": report.goal_reached,
                    "started_free_gb": round(report.started_free_bytes / 1024**3, 2),
                    "ended_free_gb": round(report.ended_free_bytes / 1024**3, 2),
                    "tiers": [
                        {
                            "name": tier.name,
                            "attempted": tier.attempted,
                            "skipped_reason": tier.skipped_reason,
                            "bytes_freed": tier.bytes_freed,
                            "estimated_bytes": tier.estimated_bytes,
                            "note": tier.note,
                        }
                        for tier in report.tiers
                    ],
                },
                indent=2,
            )
        )


# ── Main CLI command ──────────────────────────────────────────────────────


@click.command("cleanup")
@click.option(
    "--threshold",
    "-t",
    default=DEFAULT_CLEANUP_THRESHOLD_MB,
    type=int,
    help=f"Próg wielkości w MB (domyślnie {DEFAULT_CLEANUP_THRESHOLD_MB}MB)",
)
@click.option(
    "--threshold-gb",
    "threshold_gb",
    default=None,
    type=float,
    help=(
        "Próg wielkości w GB (nadpisuje --threshold). To NIE jest docelowa "
        "wolna przestrzeń — do celu czyszczenia użyj --free-gb"
    ),
)
@click.option(
    "--free-gb",
    "--target-free-gb",
    "free_gb",
    default=None,
    is_flag=False,
    flag_value=0.0,
    type=float,
    help=(
        "Czyść schodząc po bezpiecznych szczeblach aż do osiągnięcia "
        "N GB wolnego miejsca (bez wartości: domyślnie 5% dysku, min. 10 GB — "
        "próg hostguard). Uruchamiaj jako osobną akcję"
    ),
)
@click.option(
    "--services",
    "-s",
    default=None,
    help="Usługi do przeskanowania: docker,ollama,npm,pip,... (domyślnie wszystkie)",
)
@click.option(
    "--json", "json_output", is_flag=True, default=False, help="Wyjście w formacie JSON"
)
@click.option(
    "--cleanup",
    "-c",
    default=None,
    help=(
        "Wyczyść konkretną usługę "
        "(docker, docker-all, docker-old, docker-containers, docker-networks, "
        "docker-stale-services, orphaned-projects, ollama-old, snap-old, "
        "journal, user-cache, jetbrains, libvirt, gitive, docker-buildcache, docker-volumes, tmp, venvs-old, "
        "state-old, "
        "npm, ...)"
    ),
)
@click.option(
    "--artifacts",
    "artifacts_paths",
    multiple=True,
    type=click.Path(exists=True, file_okay=False, path_type=str),
    help=(
        "Magazyn artefaktów do analizy (można podać wielokrotnie). "
        "Wymagane z -c artifacts; wpisy bez referencji w manifestach, "
        "symlinkach i indeksie Git są kandydatami do usunięcia."
    ),
)
@click.option(
    "--artifacts-min-age-days",
    type=int,
    default=None,
    help="Minimalny wiek wpisu artefaktu w dniach (domyślnie 1).",
)
@click.option(
    "--artifacts-receipt-dir",
    type=click.Path(file_okay=False, path_type=str),
    default=None,
    help="Katalog na receipt każdego usunięcia artefaktów.",
)
@click.option(
    "--artifacts-build-caches/--no-artifacts-build-caches",
    default=False,
    help="Dołącz dyspozytorskie cache buildów (__pycache__, node_modules, dist…).",
)
@click.option(
    "--artifacts-system-wide/--no-artifacts-system-wide",
    default=False,
    help=(
        "Dołącz systemowe cele odzyskiwania z allowlisty (apt-archives, crash, "
        "coredumps, rotowane logi, /tmp, /var/tmp, pip/uv/npm cache, miniatury, kosz, "
        "journal). Dane prywatne użytkownika i magazyny poświadczeń pozostają chronione."
    ),
)
@click.option(
    "--docker-old",
    "docker_old",
    is_flag=True,
    default=False,
    help=(
        "Usuń nieużywane obrazy Docker i build cache starsze niż --days "
        "oraz wszystkie osierocone sieci; "
        f"domyślnie {DEFAULT_DOCKER_OLD_UNUSED_DAYS} dni, bez wolumenów"
    ),
)
@click.option(
    "--docker-all",
    "docker_all",
    is_flag=True,
    default=False,
    help=(
        "Usuń wszystkie nieużywane obrazy, build cache i osierocone sieci; "
        "nie usuwa kontenerów ani wolumenów"
    ),
)
@click.option(
    "--docker-networks",
    "docker_networks",
    is_flag=True,
    default=False,
    help=(
        "Usuń niestandardowe sieci Docker bez endpointów i sprawdź pulę adresową; "
        "chroni bridge/host/none oraz wszystkie sieci używane przez kontenery"
    ),
)
@click.option(
    "--docker-buildcache",
    "docker_buildcache",
    is_flag=True,
    default=False,
    help=(
        "Wyczyść cache WSZYSTKICH builderów buildx (w tym docker-container, "
        "których nie obejmuje docker-all) oraz wiszące obrazy <none>"
    ),
)
@click.option(
    "--docker-stale-services",
    "docker_stale_services",
    is_flag=True,
    default=False,
    help=(
        "Wybierz usługi z czystych repozytoriów Git nieaktywnych od --days dni; "
        f"domyślnie {DEFAULT_DOCKER_STALE_SERVICE_DAYS} dni; "
        "wyłączenie autostartu i zatrzymanie wymagają potwierdzeń"
    ),
)
@click.option(
    "--orphaned-projects",
    "orphaned_projects",
    is_flag=True,
    default=False,
    help=(
        "Wybierz kontenery Compose, których katalog projektu nie istnieje od "
        f"co najmniej {DEFAULT_ORPHANED_PROJECT_DAYS} dni, oraz stare drzewa "
        "agentów IDE/serwerów developerskich; zachowuje dane i chroni bieżące IDE/Codex"
    ),
)
@click.option(
    "--pin-orphan-project",
    "pin_orphan_project",
    metavar="ABSOLUTE_PATH",
    default=None,
    help=(
        "Trwale chroń dokładny katalog projektu Compose przed czyszczeniem "
        "osieroconych obciążeń; nie zmienia Dockera ani procesów"
    ),
)
@click.option(
    "--unpin-orphan-project",
    "unpin_orphan_project",
    metavar="ABSOLUTE_PATH",
    default=None,
    help="Usuń trwałą ochronę dokładnego katalogu projektu Compose",
)
@click.option(
    "--list-orphan-pins",
    "list_orphan_pins",
    is_flag=True,
    default=False,
    help="Pokaż katalogi Compose chronione przed czyszczeniem osieroconych obciążeń",
)
@click.option(
    "--pin-service",
    "pin_service",
    metavar="NAME",
    default=None,
    help=(
        "Trwale chroń krytyczny kontener/usługę Docker przed wyborem w "
        "--docker-stale-services; nie zmienia Dockera"
    ),
)
@click.option(
    "--unpin-service",
    "unpin_service",
    metavar="NAME",
    default=None,
    help="Usuń trwałą ochronę usługi Docker z listy przypięć",
)
@click.option(
    "--list-service-pins",
    "list_service_pins",
    is_flag=True,
    default=False,
    help="Pokaż usługi Docker chronione przed --docker-stale-services",
)
@click.option(
    "--exclude-service",
    "exclude_services",
    multiple=True,
    metavar="NAME",
    help=(
        "Jednorazowo wyklucz usługę/kontener Docker (można powtarzać lub rozdzielać przecinkiem) "
        "z --docker-stale-services"
    ),
)
@click.option(
    "--budget-seconds",
    "budget_seconds",
    default=None,
    type=float,
    help=(
        f"Łączny budżet czasu drabiny --free-gb w sekundach "
        f"(domyślnie {DEFAULT_FREE_TARGET_BUDGET_SECONDS:g} s)"
    ),
)
@click.option(
    "--process-hours",
    default=DEFAULT_STALE_PROCESS_HOURS,
    type=float,
    show_default=True,
    help="Minimalny wiek jawnie wybieranych agentów IDE i serwerów developerskich",
)
@click.option(
    "--ollama-old",
    "ollama_old",
    is_flag=True,
    default=False,
    help=(
        "Usuń modele Ollama niezmieniane od --days dni "
        f"(domyślnie {DEFAULT_OLLAMA_OLD_UNUSED_DAYS}); pomija modele aktualnie uruchomione"
    ),
)
@click.option(
    "--docker-volumes",
    "docker_volumes",
    is_flag=True,
    default=False,
    help=(
        "Wybierz i usuń nieużywane wolumeny Dockera (nazwa, projekt Compose, wiek, "
        "rozmiar przez du/sudo -n); filtry --days i --match; --yes pomija "
        "wolumeny wyglądające na dane"
    ),
)
@click.option(
    "--match",
    "match",
    default=None,
    help="Dla --docker-volumes: fragmenty nazw rozdzielone przecinkami, np. ollama,huggingface",
)
@click.option(
    "--include-data",
    "include_data",
    is_flag=True,
    default=False,
    help="Dla --docker-volumes z --yes: usuń także wolumeny wyglądające na dane (jawny opt-in)",
)
@click.option(
    "--snap-old",
    "snap_old",
    is_flag=True,
    default=False,
    help=(
        "Usuń wyłączone rewizje snapów (snap list --all + snap remove "
        "--revision); aktywne rewizje są zawsze chronione"
    ),
)
@click.option(
    "--journal",
    "journal_cleanup",
    is_flag=True,
    default=False,
    help=(
        "Pokaż rozmiar dziennika systemd i przytnij go przez "
        "journalctl --vacuum-size/--vacuum-time"
    ),
)
@click.option(
    "--syslog",
    "syslog_cleanup",
    is_flag=True,
    default=False,
    help="Usuń stare rotacje sysloga (/var/log/syslog.[0-9]*) przez sudo",
)
@click.option(
    "--user-cache",
    "user_cache",
    is_flag=True,
    default=False,
    help=(
        "Wybierz i usuń duże katalogi z ~/.cache; --yes usuwa tylko znane "
        "regenerowalne cache; ~/Videos i ~/Downloads nigdy nie są ruszane"
    ),
)
@click.option(
    "--jetbrains",
    "jetbrains",
    is_flag=True,
    default=False,
    help=(
        "Usuń stare wersje IDE z Toolbox (ch-*) i nieużywane dane wersji; "
        "cache systemowy i LocalHistory w ~/.cache/JetBrains są chronione"
    ),
)
@click.option(
    "--libvirt",
    "libvirt",
    is_flag=True,
    default=False,
    help=(
        "Usuń obrazy z ~/.local/share/libvirt/images niepodpięte pod żadną "
        "domenę; bez dostępu do virsh usuwanie wymaga ręcznego wyboru"
    ),
)
@click.option(
    "--gitive",
    "gitive",
    is_flag=True,
    default=False,
    help=(
        "Usuń izolowane workspace'y z ~/.local/share/gitive-isolated; "
        "workspace'y powiązane z kontenerami wymagają ręcznego wyboru"
    ),
)
@click.option(
    "--tmp",
    "tmp_cleanup",
    is_flag=True,
    default=False,
    help="Usuń pliki i katalogi w /tmp starsze niż retencja (domyślnie 24h / 1 dzień)",
)
@click.option(
    "--trash",
    "trash_cleanup",
    is_flag=True,
    default=False,
    help="Usuń pliki z kosza użytkownika (~/.local/share/Trash) starsze niż retencja (domyślnie 14 dni)",
)
@click.option(
    "--thumbnails",
    "thumbnails_cleanup",
    is_flag=True,
    default=False,
    help="Usuń wygenerowane miniaturki (~/.cache/thumbnails) starsze niż retencja (domyślnie 30 dni)",
)
@click.option(
    "--state-old",
    "state_old",
    is_flag=True,
    default=False,
    help=(
        "Przytnij partycje dzienne YYYY/MM/DD w ~/.local/state i ~/.local/share "
        f"starsze niż --days (domyślnie {DEFAULT_STATE_OLD_DAYS}); bieżący dzień "
        "i pliki poza partycjami pozostają"
    ),
)
@click.option(
    "--projects-old",
    "projects_old",
    is_flag=True,
    default=False,
    help=(
        "Usuń bezpieczne artefakty (venv/.venv, node_modules, target, cache) "
        f"w projektach nieużywanych od > --days dni (domyślnie {PROJECT_SCAN_STALE_DAYS})"
    ),
)
@click.option(
    "--ai-sessions",
    "ai_sessions",
    is_flag=True,
    default=False,
    help=(
        "Usuń stare sesje i transkrypty agentów AI (Codex, Antigravity, Claude) "
        f"starsze niż --days (domyślnie {DEFAULT_AI_SESSIONS_RETENTION_DAYS}); "
        "otwarte sesje i metadane są chronione"
    ),
)
@click.option(
    "--uncrash-pending",
    "uncrash_pending",
    is_flag=True,
    default=False,
    help=(
        "Pokaż lub usuń (pod blokadą uncrash) wyłącznie stare katalogi "
        ".pending-* w ~/.local/state/uncrash/snapshots; zweryfikowane snapshoty "
        "pozostają chronione"
    ),
)
@click.option(
    "--adapters",
    "adapters",
    is_flag=True,
    default=False,
    help=(
        "Pokaż wykryte opcjonalne biblioteki i CLI z rodziny semcod/fix* oraz uncrash "
        "(tylko odczyt)"
    ),
)
@click.option(
    "--releases-old",
    is_flag=True,
    default=False,
    help=(
        "Pokaż stare wydania programów (.../releases/<rewizja>), których nic nie wskazuje; "
        "usuwa tylko z --match jednego magazynu i --yes, zostawia 3 najnowsze"
    ),
)
@click.option(
    "--venvs-old",
    is_flag=True,
    help="Stare venv/.venv w nieaktywnych projektach; domyślnie 30 dni",
)
@click.option(
    "--projects-path",
    type=click.Path(file_okay=False),
    help="Katalog projektów dla --venvs-old lub --projects-old (domyślnie ~/github)",
)
@click.option(
    "--days",
    default=None,
    type=int,
    help=(
        "Wiek w dniach dla --tmp (domyślnie 1) lub --trash (domyślnie 14) lub --thumbnails (domyślnie 30) "
        "lub --venvs-old (domyślnie 30) lub --docker-old "
        f"(domyślnie {DEFAULT_DOCKER_OLD_UNUSED_DAYS}), --docker-networks "
        f"(domyślnie {DEFAULT_DOCKER_NETWORK_AGE_DAYS}, czyli wszystkie nieużywane), "
        "--docker-stale-services "
        f"(domyślnie {DEFAULT_DOCKER_STALE_SERVICE_DAYS}) "
        "lub --orphaned-projects "
        f"(domyślnie {DEFAULT_ORPHANED_PROJECT_DAYS}) "
        "lub --ollama-old "
        f"(domyślnie {DEFAULT_OLLAMA_OLD_UNUSED_DAYS})"
    ),
)
@click.option(
    "--retention",
    default=None,
    type=str,
    help="Retencja wiekowa dla czyszczenia, np. 24h, 12h, 1d, 7d, 30d, 90d (nadpisuje --days)",
)
@click.option(
    "--hours",
    default=None,
    type=float,
    help="Retencja w godzinach (np. 24 dla 24h, 12 dla 12h; alternatywa dla --days)",
)
@click.option(
    "--policy",
    "--retention-policy",
    "policy_matrix",
    is_flag=True,
    default=False,
    help="Wyświetl tabelę przejrzystości retencji i bezpośrednich opcji czyszczenia",
)
@click.option(
    "--dry-run",
    is_flag=True,
    default=False,
    help="Symuluj czyszczenie bez faktycznego usuwania",
)
@click.option(
    "--list",
    "list_only",
    is_flag=True,
    default=False,
    help="Tylko wyświetl listę bez interakcji",
)
@click.option(
    "--yes",
    "-y",
    "yes",
    is_flag=True,
    default=False,
    help="Bez pytań — wykonaj wszystkie bezpieczne pozycje (SSH/cron/CI)",
)
@click.option(
    "--privileged/--no-privileged",
    "privileged",
    default=None,
    help=(
        "Dla --free-gb: uruchamiaj także pule uprzywilejowane "
        "(journalctl, snap, syslog) przez sudo -n, gdy cel nie został osiągnięty"
    ),
)
@click.option(
    "--full",
    "-f",
    "full_analysis",
    is_flag=True,
    default=False,
    help="Pełna analiza systemu (DNF, kernels, logs, Docker, cache)",
)
def cleanup_services(
    threshold,
    threshold_gb,
    services,
    json_output,
    cleanup,
    docker_old,
    docker_all,
    docker_buildcache,
    docker_networks,
    docker_stale_services,
    orphaned_projects,
    pin_orphan_project,
    unpin_orphan_project,
    list_orphan_pins,
    pin_service,
    unpin_service,
    list_service_pins,
    exclude_services,
    budget_seconds,
    process_hours,
    ollama_old,
    docker_volumes,
    match,
    include_data,
    snap_old,
    journal_cleanup,
    syslog_cleanup,
    user_cache,
    jetbrains,
    libvirt,
    gitive,
    tmp_cleanup,
    trash_cleanup,
    thumbnails_cleanup,
    state_old,
    projects_old,
    ai_sessions,
    uncrash_pending,
    adapters,
    releases_old,
    venvs_old,
    projects_path,
    days,
    retention,
    hours,
    policy_matrix,
    dry_run,
    list_only,
    yes,
    free_gb,
    privileged,
    full_analysis,
    artifacts_paths=(),
    artifacts_min_age_days=None,
    artifacts_receipt_dir=None,
    artifacts_build_caches=False,
    artifacts_system_wide=False,
) -> None:
    """
    Skanuje i czyści dane usług przekraczające próg.

    \b
    Wyszukuje dane usług (Docker, Ollama, npm, pip, yarn, pnpm, conda,
    gradle, cargo, go, flutter, android, chrome, vscode, huggingface,
    terraform, snap, flatpak, brew, nix, i wiele innych) które zajmują
    więcej miejsca niż podany próg (domyślnie 500MB) i pozwala je usunąć.

    \b
    Przykłady:
      fixos cleanup                    # skanuj wszystkie usługi
      fixos cleanup -t 1000           # próg 1000MB (1GB)
      fixos cleanup -s docker,ollama  # tylko Docker i Ollama
      fixos cleanup --list              # tylko lista, bez czyszczenia
      fixos cleanup --yes               # bez pytań: wszystkie bezpieczne
      fixos cleanup --free-gb           # czyść schodami do domyślnego progu 5% dysku (min. 10 GB)
      fixos cleanup --free-gb 10        # czyść schodami aż do 10 GB wolnego
      fixos cleanup --free-gb 10 --dry-run # tylko symulacja drabiny
      fixos cleanup -c docker --dry-run  # tylko cache buildów >7 dni
      fixos cleanup --docker-all --dry-run
      # wszystkie unused images/cache + osierocone sieci
      fixos cleanup --docker-old --days 30 --dry-run
      # stare obrazy/cache + osierocone sieci
      fixos cleanup --docker-networks --dry-run
      # sieci bez endpointów; wykonanie kończy test puli adresowej
      fixos cleanup --docker-stale-services --dry-run
      # podgląd usług z repozytoriów nieaktywnych od 3+ dni
      fixos cleanup --docker-stale-services --days 7
      # wybór usług, potwierdzenie restart=no i opcjonalnego zatrzymania
      fixos cleanup --orphaned-projects --days 3 --dry-run
      # brakujące katalogi Compose i stare lokalne drzewa procesów
      fixos cleanup --orphaned-projects --days 3 --process-hours 12
      # dokładny wybór; zatrzymuje obciążenia, zachowuje kontenery i wolumeny
      fixos cleanup --pin-orphan-project /absolute/missing/project
      # trwała ochrona wszystkich kontenerów z dokładnie tym katalogiem Compose
      fixos cleanup --list-orphan-pins
      # lista ochrony; --json udostępnia wynik maszynowo
      fixos cleanup --unpin-orphan-project /absolute/missing/project
      # usuwa ochronę, ale nie zmienia Dockera ani procesów
      fixos cleanup --ollama-old --days 90 --dry-run
      fixos cleanup --docker-volumes --list   # nieużywane wolumeny: nazwa, projekt, wiek, rozmiar
      fixos cleanup --docker-volumes --match ollama,huggingface --days 90
      # modele Ollama niezmieniane od 90+ dni
      fixos cleanup -c ollama-old
      fixos cleanup --snap-old          # wyłączone rewizje snapów
      fixos cleanup --journal           # przycięcie dziennika systemd
      fixos cleanup --user-cache --list # duże katalogi ~/.cache
      fixos cleanup --jetbrains         # stare IDE Toolbox; cache i historia chronione
      fixos cleanup --libvirt           # obrazy VM niepodpięte pod domeny
      fixos cleanup --gitive            # stare izolowane workspace'y gitive
      fixos cleanup --policy            # przejrzysta tabela retencji i bezpośrednich opcji
      fixos cleanup --tmp --retention 24h # pliki w /tmp starsze niż 24 godziny
      fixos cleanup --trash --retention 14d # pliki w koszu starsze niż 14 dni
      fixos cleanup --thumbnails --retention 30d # miniaturki starsze niż 30 dni
      fixos cleanup --tmp --days 1 --dry-run # pliki i katalogi w /tmp starsze niż 1 dzień
      fixos cleanup --venvs-old --days 30 --dry-run
      fixos cleanup --venvs-old --projects-path ~/work --days 60
      fixos cleanup -c artifacts --artifacts ~/github/paxlet-com/artifacts/inputs --list
      # magazyn content-addressed: chroni referencje z manifestów, symlinków i Git
      fixos cleanup -c artifacts --artifacts ./inputs --artifacts-min-age-days 7 \\
        --artifacts-receipt-dir ./runs/receipts --artifacts-build-caches
      fixos cleanup --full              # pełna analiza systemu
    """
    req = CleanupCliRequest(
        threshold=threshold,
        threshold_gb=threshold_gb,
        services=services,
        json_output=json_output,
        cleanup=cleanup,
        docker_old=docker_old,
        docker_all=docker_all,
        docker_buildcache=docker_buildcache,
        docker_networks=docker_networks,
        docker_stale_services=docker_stale_services,
        orphaned_projects=orphaned_projects,
        pin_orphan_project=pin_orphan_project,
        unpin_orphan_project=unpin_orphan_project,
        list_orphan_pins=list_orphan_pins,
        pin_service=pin_service,
        unpin_service=unpin_service,
        list_service_pins=list_service_pins,
        exclude_services=tuple(exclude_services),
        budget_seconds=budget_seconds,
        process_hours=process_hours,
        ollama_old=ollama_old,
        docker_volumes=docker_volumes,
        match=match,
        include_data=include_data,
        snap_old=snap_old,
        journal_cleanup=journal_cleanup,
        syslog_cleanup=syslog_cleanup,
        user_cache=user_cache,
        jetbrains=jetbrains,
        libvirt=libvirt,
        gitive=gitive,
        tmp_cleanup=tmp_cleanup,
        trash_cleanup=trash_cleanup,
        thumbnails_cleanup=thumbnails_cleanup,
        state_old=state_old,
        projects_old=projects_old,
        ai_sessions=ai_sessions,
        uncrash_pending=uncrash_pending,
        adapters=adapters,
        releases_old=releases_old,
        venvs_old=venvs_old,
        projects_path=projects_path,
        days=days,
        retention=retention,
        hours=hours,
        policy_matrix=policy_matrix,
        dry_run=dry_run,
        list_only=list_only,
        yes=yes,
        free_gb=free_gb,
        privileged=privileged,
        full_analysis=full_analysis,
        artifacts_paths=tuple(artifacts_paths),
        artifacts_min_age_days=artifacts_min_age_days,
        artifacts_receipt_dir=artifacts_receipt_dir,
        artifacts_build_caches=artifacts_build_caches,
        artifacts_system_wide=artifacts_system_wide,
    )
    route = resolve_cleanup_route(req)
    if route.kind == "error":
        if route.error_kind == "usage_error":
            raise click.UsageError(route.error_message)
        click.echo(click.style(route.error_message, fg="red"))
        return
    _dispatch_cleanup_route(req, route)


def _dispatch_space_action(req: CleanupCliRequest, route: CleanupRouteDecision) -> None:
    eff = route.effective_days
    handlers = {
        "snap-old": _cleanup_snap_old,
        "journal": _cleanup_journal,
        "syslog": _cleanup_syslog,
        "user-cache": _cleanup_user_cache,
        "jetbrains": _cleanup_jetbrains,
        "libvirt": _cleanup_libvirt,
        "gitive": _cleanup_gitive,
        "docker-buildcache": _cleanup_docker_buildcache,
        "docker-volumes": lambda j, d, lst, y: _cleanup_docker_volumes(
            j,
            d,
            lst,
            y,
            days=eff,
            match=[t.strip() for t in (req.match or "").split(",") if t.strip()],
            include_data=req.include_data,
        ),
        "tmp": lambda j, d, lst, y: _cleanup_tmp(
            j, d, lst, y, days=eff if eff is not None else DEFAULT_TMP_UNUSED_DAYS
        ),
        "trash": lambda j, d, lst, y: _cleanup_trash(
            j, d, lst, y, days=eff if eff is not None else DEFAULT_TRASH_UNUSED_DAYS
        ),
        "thumbnails": lambda j, d, lst, y: _cleanup_thumbnails(
            j, d, lst, y, days=eff if eff is not None else DEFAULT_THUMBNAILS_UNUSED_DAYS
        ),
        "state-old": lambda j, d, lst, y: _cleanup_state_old(
            j, d, lst, y, days=int(eff) if eff is not None else DEFAULT_STATE_OLD_DAYS
        ),
        "projects-old": lambda j, d, lst, y: _cleanup_projects_old(
            j,
            d,
            lst,
            y,
            days=int(eff) if eff is not None else PROJECT_SCAN_STALE_DAYS,
            base_dir=req.projects_path,
        ),
        "ai-sessions": lambda j, d, lst, y: _cleanup_ai_sessions(
            j,
            d,
            lst,
            y,
            days=int(eff) if eff is not None else DEFAULT_AI_SESSIONS_RETENTION_DAYS,
            match=[t.strip() for t in (req.match or "").split(",") if t.strip()],
        ),
        "uncrash-pending": lambda j, d, lst, y: _cleanup_uncrash_pending(
            j,
            d,
            lst,
            y,
            stale_after_seconds=max(1, int(round(eff * 86400))) if eff is not None else 86400,
        ),
        "adapters": lambda j, _d, _lst, _y: _display_sibling_adapters(j),
        "releases-old": lambda j, d, lst, y: _cleanup_releases(
            j,
            d,
            lst,
            y,
            match=req.match,
            **({"min_age_days": eff} if eff is not None else {}),
        ),
    }
    handlers[route.action_name](req.json_output, req.dry_run, req.list_only, req.yes)


def _run_service_plan_route(
    req: CleanupCliRequest,
    route: CleanupRouteDecision,
    scanner: ServiceDataScanner,
) -> None:
    typed_plan = plan_service_cleanup(scanner, selected_services=route.service_filter)
    plan = typed_plan.raw_plan
    if req.json_output:
        import json

        click.echo(json.dumps(plan, indent=2, default=str))
        return

    _display_cleanup_summary(plan, route.threshold_mb)
    if typed_plan.services_found == 0:
        return

    for svc in plan["services"]:
        _display_service_item(svc)

    if req.yes:
        _execute_yes_cleanup(plan, scanner, dry_run=req.dry_run, service_plan=typed_plan)
        return

    _run_interactive_cleanup(
        plan,
        req.list_only,
        scanner,
        dry_run=req.dry_run,
        service_plan=typed_plan,
    )


def _dispatch_scanner_route(req: CleanupCliRequest, route: CleanupRouteDecision) -> None:
    scanner = ServiceDataScanner(threshold_mb=route.threshold_mb)
    eff = route.effective_days
    if route.kind == "docker_all":
        _cleanup_docker_all_unused(scanner, req.json_output, req.dry_run)
    elif route.kind == "docker_containers":
        _cleanup_docker_containers(scanner, req.json_output, req.dry_run)
    elif route.kind == "docker_old":
        days_val = int(eff) if eff is not None else DEFAULT_DOCKER_OLD_UNUSED_DAYS
        _cleanup_docker_old_unused(scanner, days_val, req.json_output, req.dry_run)
    elif route.kind == "docker_networks":
        days_val = int(eff) if eff is not None else DEFAULT_DOCKER_NETWORK_AGE_DAYS
        _cleanup_docker_networks(scanner, days_val, req.json_output, req.dry_run)
    elif route.kind == "ollama_old":
        days_val = int(eff) if eff is not None else DEFAULT_OLLAMA_OLD_UNUSED_DAYS
        _cleanup_ollama_old_unused(scanner, days_val, req.json_output, req.dry_run)
    elif route.kind == "single_service":
        if route.action_name == "flatpak":
            _cleanup_flatpak_detailed(scanner, req.json_output, req.dry_run)
        else:
            _cleanup_single_service(
                route.action_name, scanner, req.json_output, req.dry_run, yes=req.yes
            )
    else:
        _run_service_plan_route(req, route, scanner)


def _dispatch_cleanup_route(req: CleanupCliRequest, route: CleanupRouteDecision) -> None:
    eff = route.effective_days
    if route.kind == "artifacts":
        _cleanup_artifacts(
            req.json_output,
            req.dry_run,
            req.list_only,
            req.yes,
            paths=list(req.artifacts_paths),
            min_age_days=req.artifacts_min_age_days,
            receipt_dir=req.artifacts_receipt_dir,
            include_build_caches=req.artifacts_build_caches,
            include_system=req.artifacts_system_wide,
        )
    elif route.kind == "policy_matrix":
        _display_cleanup_policies(json_output=req.json_output)
    elif route.kind == "venvs_old":
        _cleanup_venvs(
            req.json_output,
            req.dry_run,
            req.list_only,
            req.yes,
            days=int(eff) if eff is not None else None,
            path=req.projects_path,
        )
    elif route.kind == "free_target":
        if req.free_gb is not None and (not math.isfinite(req.free_gb) or req.free_gb < 0):
            raise click.BadParameter(
                "Cel musi być skończoną liczbą nieujemną",
                param_hint="--free-gb",
            )
        if req.budget_seconds is not None and (
            not math.isfinite(req.budget_seconds) or req.budget_seconds <= 0
        ):
            raise click.BadParameter(
                "Budżet czasu musi być skończoną liczbą dodatnią",
                param_hint="--budget-seconds",
            )
        goal_gb = (
            float(req.free_gb)
            if (req.free_gb is not None and req.free_gb > 0)
            else default_free_target_gb("/")
        )
        free_target_kwargs: dict[str, object] = {}
        if req.yes or req.privileged is not None:
            free_target_kwargs["yes"] = req.yes
            free_target_kwargs["privileged"] = req.privileged
        if req.budget_seconds is not None:
            free_target_kwargs["budget_seconds"] = req.budget_seconds
        _run_free_target_mode(
            goal_gb=goal_gb,
            threshold_mb=route.threshold_mb,
            json_output=req.json_output,
            dry_run=req.dry_run,
            days=eff,
            **free_target_kwargs,
        )
    elif route.kind == "orphan_pins":
        _manage_orphan_pins(
            pin_path=req.pin_orphan_project,
            unpin_path=req.unpin_orphan_project,
            list_pins=req.list_orphan_pins,
            json_output=req.json_output,
        )
    elif route.kind == "service_pins":
        _manage_service_pins(
            pin_name=req.pin_service,
            unpin_name=req.unpin_service,
            list_pins=req.list_service_pins,
            json_output=req.json_output,
        )
    elif route.kind == "full_analysis":
        _cleanup_full_system(req.json_output, req.dry_run)
    elif route.kind == "space_action":
        _dispatch_space_action(req, route)
    elif route.kind == "docker_stale_services":
        days_val = int(eff) if eff is not None else DEFAULT_DOCKER_STALE_SERVICE_DAYS
        _cleanup_docker_stale_services(
            days_val,
            req.json_output,
            req.dry_run,
            req.list_only,
            exclude_services=req.exclude_services,
        )
    elif route.kind == "orphaned_projects":
        days_val = int(eff) if eff is not None else DEFAULT_ORPHANED_PROJECT_DAYS
        _cleanup_orphaned_projects(
            days_val, req.process_hours, req.json_output, req.dry_run, req.list_only
        )
    else:
        _dispatch_scanner_route(req, route)
