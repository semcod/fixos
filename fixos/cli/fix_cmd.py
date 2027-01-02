"""
Fix command for fixOS CLI - diagnostics and repair session with LLM
"""

import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import click

from fixos.agent.autonomous import AgentReport, run_autonomous_session
from fixos.agent.hitl import run_hitl_session
from fixos.cli._cleanup_free_target import default_free_target_gb
from fixos.cli.output_formatter import OutputFormatter
from fixos.cli.shared import BANNER, add_common_options, add_shared_options
from fixos.config import FixOsConfig, interactive_provider_setup
from fixos.constants import (
    DEFAULT_SESSION_TIMEOUT,
    DISK_USAGE_CRITICAL,
    MAX_FIXES_DEFAULT,
    MAX_SEARCH_QUERY_LENGTH,
)

PRESERVE_IDE_OVERRIDES: dict[str, bool] = {
    "clean_jetbrains": False,
    "clean_user_cache": False,
    "clean_build_cache": False,
    "clean_projects_old": False,
    "clean_trash": False,
    "clean_services": True,
}


def apply_preserve_ide_profile(
    values: Mapping[str, Any], explicit: set[str] | None = None
) -> dict[str, Any]:
    """Overlay the IDE-preserving cleanup profile on auto-cleanup flags.

    The profile keeps the caches an IDE or editor relies on (JetBrains
    indices, shared user caches, generic build caches, stale project
    artifacts and the trash) while still allowing service-data cleanup, so an
    autonomous storage guard can reclaim Docker/Ollama data instead of
    reclaiming nothing. Flags explicitly provided on the command line are
    preserved, so an operator can still override any profile value.
    """
    explicit = explicit or set()
    result = dict(values)
    for name, value in PRESERVE_IDE_OVERRIDES.items():
        if name not in explicit:
            result[name] = value
    return result


def _collect_diagnostics(
    modules: str, disc: bool, fmt: OutputFormatter, output: str
) -> dict:
    """Run quick-first diagnostics and optionally disk analysis."""
    selected_modules = modules.split(",") if modules else None
    from fixos.diagnostics.quick_snapshot import collect_quick_snapshot

    quick_snapshot = collect_quick_snapshot()
    data: dict = {"quick": quick_snapshot}
    if not fmt.is_machine:
        from fixos.cli.quick_cmd import render_quick_snapshot

        render_quick_snapshot(quick_snapshot)

    if disc and not modules:
        pass
    else:
        fmt.status("\nZbieranie diagnostyki rozszerzonej...", fg="yellow")
        from fixos.diagnostics import get_full_diagnostics
        from fixos.diagnostics.system_checks import DEFAULT_DIAGNOSTIC_MODULES

        diagnostic_modules = selected_modules or list(DEFAULT_DIAGNOSTIC_MODULES)
        data.update(
            get_full_diagnostics(diagnostic_modules, progress_callback=fmt.progress)
        )

    if disc:
        from fixos.cli.scan_cmd import _run_disk_analysis

        _run_disk_analysis(data, fmt=fmt, is_fix_mode=True)

    if output:
        from fixos.utils.anonymizer import anonymize

        anon_str, _ = anonymize(str(data))
        try:
            Path(output).write_text(
                json.dumps(
                    {"anonymized": anon_str, "raw": data},
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                ),
                encoding="utf-8",
            )
            fmt.status(f"Raport: {output}", fg="green")
        except Exception as e:  # noqa: BLE001
            fmt.status(f"Błąd zapisu: {e}")

    return data


def _run_agent_session(
    cfg,
    data: dict,
    max_fixes: int,
    *,
    auto_confirm: bool = False,
    use_llm: bool | None = None,
    dry_run: bool = False,
) -> Any:
    """Dispatch to the appropriate agent session based on cfg.agent_mode."""
    if cfg.agent_mode == "autonomous":
        return run_autonomous_session(
            diagnostics=data,
            config=cfg,
            show_data=cfg.show_anonymized_data,
            max_fixes=max_fixes,
            auto_confirm=auto_confirm,
            use_llm=use_llm,
            dry_run=dry_run,
        )
    else:
        return run_hitl_session(
            diagnostics=data,
            config=cfg,
            show_data=cfg.show_anonymized_data,
            dry_run=dry_run,
        )


@click.command()
@add_common_options
@click.option(
    "--mode",
    type=click.Choice(["hitl", "autonomous"]),
    default=None,
    help="Tryb: hitl (domyślny) lub autonomous",
)
@click.option(
    "--timeout",
    default=DEFAULT_SESSION_TIMEOUT,
    show_default=True,
    help="Timeout sesji agenta (sekundy)",
)
@click.option(
    "--modules",
    "-M",
    default=None,
    help=(
        "Moduły diagnostyki: audio,thumbnails,hardware,system,... "
        "(domyślnie szybki zestaw bez głębokiego skanu plików; użyj 'all')"
    ),
)
@click.option(
    "--no-show-data",
    is_flag=True,
    default=False,
    help="Nie pokazuj danych diagnostycznych (tylko podsumowanie)",
)
@click.option("--output", "-o", default=None, help="Zapisz log sesji do JSON")
@click.option(
    "--max-fixes",
    default=MAX_FIXES_DEFAULT,
    show_default=True,
    help="Maksymalna liczba napraw w sesji",
)
@click.option(
    "--no-llm",
    is_flag=True,
    default=False,
    help="Tryb deterministyczny bez LLM (heurystyki i bezpieczne naprawy)",
)
@click.option(
    "--yes",
    "-y",
    is_flag=True,
    default=False,
    help="Nie pytaj o potwierdzenie przed startem trybu autonomicznego",
)
@add_shared_options
def fix(
    provider,
    token,
    model,
    no_banner,
    mode,
    timeout,
    modules,
    no_show_data,
    output,
    max_fixes,
    no_llm,
    yes,
    disc,
    dry_run,
    interactive,
    json_output,
    yaml_output,
    llm_fallback,
    show_raw,
) -> None:
    """
    Przeprowadza pełną diagnostykę i uruchamia sesję naprawczą z LLM lub heurystykami.

    \b
    Tryby:
      hitl        – Human-in-the-Loop (pyta o każdą akcję) [domyślny]
      autonomous  – Agent sam wykonuje komendy (działa również bez LLM!)

    \b
    Pipeline (synchroniczny, bez interakcji):
      fixos fix --yaml --no-interactive       # diagnostyka → YAML
      fixos fix --yaml --no-interactive --disc # diagnostyka + dysk → YAML

    \b
    Opcje dyskowe:
      --disc      – Analiza zajętości dysku + grupowanie przyczyn
      --dry-run   – Symulacja bez wykonywania akcji
      --json      – Wyjście w formacie JSON
      --yaml      – Wyjście w formacie YAML (pipe-safe)
      --llm-fallback – Użyj LLM gdy heurystyki nie wystarczą

    \b
    Przykłady:
      fixos fix                              # domyślnie hitl + Gemini z .env
      fixos fix --disc                       # z analizą dysku
      fixos fix --disc --dry-run             # analiza dysku bez wykonywania
      fixos fix --mode autonomous            # tryb autonomiczny (z LLM lub bez LLM)
      fixos fix --mode autonomous --no-llm   # autonomiczna naprawa bez LLM
      fixos fix --modules audio,thumbnails   # tylko audio i thumbnails
      fixos fix --modules all                # także głęboki skan plików
      fixos fix --yaml --no-interactive      # pipeline mode → YAML
      fixos fix --provider openai --token sk-...
    """
    fmt = OutputFormatter.from_flags(yaml_output=yaml_output, json_output=json_output)

    if not no_banner:
        fmt.banner(BANNER)

    # ── Pipeline mode: --yaml/--json + --no-interactive ──────
    if fmt.is_machine and not interactive:
        fmt.status("Pipeline mode: diagnostyka → structured output", fg="cyan")
        data = _collect_diagnostics(modules, disc, fmt, output)
        fmt.status("Diagnostyka gotowa.", fg="green")
        content = fmt.format_diagnostics(data)
        click.echo(content)
        return

    # ── Interactive / LLM / Heuristic mode ───────────────────
    cfg = FixOsConfig.load(
        provider=provider,
        api_key=token,
        model=model,
        agent_mode=mode,
        session_timeout=timeout,
        show_anonymized_data=not no_show_data,
    )

    if mode:
        cfg.agent_mode = mode

    use_llm = not no_llm and llm_fallback
    errors = cfg.validate() if use_llm else []

    if not use_llm:
        fmt.status(
            "\nTryb deterministyczny (bez LLM) — używam lokalnych heurystyk.",
            fg="yellow",
        )
    elif errors:
        if cfg.agent_mode == "autonomous" or disc or not interactive or yes:
            fmt.status(
                "\nBrak konfiguracji LLM — przełączam na tryb deterministyczny (bez LLM).",
                fg="yellow",
            )
            use_llm = False
        else:
            click.echo(click.style("\nBrak konfiguracji LLM.", fg="yellow"))
            new_cfg = interactive_provider_setup()
            if new_cfg is None:
                click.echo(
                    click.style(
                        "Anulowano. Użyj: fixos auto (bez LLM) lub fixos llm aby zobaczyć providery.",
                        fg="red",
                    )
                )
                sys.exit(1)
            cfg = new_cfg
            errors = cfg.validate()
            if errors:
                for err in errors:
                    click.echo(click.style(f"{err}", fg="red"))
                sys.exit(1)

    fmt.status("\nKonfiguracja:", fg="cyan")
    click.echo(cfg.summary())
    if dry_run:
        fmt.status("  Tryb: DRY-RUN (komendy nie będą wykonywane)", fg="yellow")
    if disc:
        fmt.status("  Analiza dysku: Włączona", fg="blue")

    data = _collect_diagnostics(modules, disc, fmt, output)
    fmt.status("Diagnostyka gotowa.\n", fg="green")

    if disc and "disk_analysis" in data:
        return handle_disk_cleanup_mode(
            data["disk_analysis"],
            cfg,
            dry_run,
            interactive and not yes,
            json_output,
            llm_fallback and use_llm,
        )

    if not use_llm and hasattr(cfg, "gemini_transport"):
        cfg.gemini_transport = "openai"

    _run_agent_session(
        cfg,
        data,
        max_fixes,
        auto_confirm=(yes or not interactive),
        use_llm=use_llm,
        dry_run=dry_run,
    )


def _is_interactive_terminal() -> bool:
    try:
        return sys.stdin.isatty() and sys.stdout.isatty()
    except (AttributeError, OSError):
        return False


def _build_memory_cleaner():
    from fixos.diagnostics.memory_candidates import IdleMemoryCandidateCleaner

    return IdleMemoryCandidateCleaner()


def _format_memory_rank_line(entry: dict[str, Any], fmt_bytes) -> str:
    label = " ".join(entry.get("command") or [entry.get("name") or "?"])[:80]
    tags = ["chroniony"] if entry.get("protected") else []
    if entry.get("allowlisted_gui_app"):
        tags.append("GUI")
    tag_suffix = f" [{' · '.join(tags)}]" if tags else ""
    return (
        f"    • {label} (PID {entry['pid']}): "
        f"RSS {fmt_bytes(entry['rss_bytes'])} + VmSwap {fmt_bytes(entry['vmswap_bytes'])} = "
        f"{fmt_bytes(entry['total_memory_bytes'])} · CPU {entry['cpu_percent']:.1f}% · "
        f"wiek {entry['age_hours']:.1f}h · bezczynny {entry['idle_hours']:.1f}h{tag_suffix}"
    )


@click.command("auto")
@add_common_options
@click.option(
    "--dry-run",
    is_flag=True,
    default=False,
    help="Symuluj wykonanie bez usuwania plików i uruchamiania komend",
)
@click.option(
    "--yes/--interactive",
    "-y",
    "yes",
    default=True,
    show_default=True,
    help="Wykonuj automatycznie bezpieczne naprawy i czyszczenie bez pytań",
)
@click.option(
    "--no-llm/--llm",
    "no_llm",
    default=True,
    show_default=True,
    help="Działaj bez LLM (deterministyczne heurystyki i czyszczenie dysku)",
)
@click.option(
    "--disc/--no-disc",
    "--disk/--no-disk",
    "disc",
    default=True,
    show_default=True,
    help="Automatycznie zwolnij bezpieczne miejsce na dysku (/tmp, ~/.cache, kosz, miniatury, IDE)",
)
@click.option(
    "--tmp/--no-tmp",
    "clean_tmp",
    default=True,
    show_default=True,
    help="Czyść przedawnione pliki z /tmp",
)
@click.option(
    "--user-cache/--no-user-cache",
    "clean_user_cache",
    default=True,
    show_default=True,
    help="Czyść bezpieczne, regenerowalne katalogi w ~/.cache (pip, uv, npm, itp.)",
)
@click.option(
    "--trash/--no-trash",
    "clean_trash",
    default=False,
    show_default=True,
    help="Opcjonalnie czyść przedawnione pliki z kosza (~/.local/share/Trash)",
)
@click.option(
    "--thumbnails/--no-thumbnails",
    "clean_thumbnails",
    default=True,
    show_default=True,
    help="Czyść stare miniaturki (~/.cache/thumbnails)",
)
@click.option(
    "--jetbrains/--no-jetbrains",
    "clean_jetbrains",
    default=True,
    show_default=True,
    help="Czyść stare wersje IDE z Toolbox i cache ~/.cache/JetBrains",
)
@click.option(
    "--build-cache/--no-build-cache",
    "clean_build_cache",
    default=True,
    show_default=True,
    help="Czyść regenerowalne cache kompilacji/pakietów (Cargo target/debug, ~/.npm/_cacache, archiwa conda)",
)
@click.option(
    "--state-old/--no-state-old",
    "clean_state_old",
    default=False,
    show_default=True,
    help="Opcjonalnie przytnij dzienne partycje stanu aplikacji YYYY/MM/DD starsze niż 7 dni",
)
@click.option(
    "--projects-old/--no-projects-old",
    "clean_projects_old",
    default=False,
    show_default=True,
    help="Opcjonalnie usuń artefakty (venv/.venv, node_modules, target, cache) w projektach nieużywanych od 7 dni",
)
@click.option(
    "--snap-old/--no-snap-old",
    "clean_snap_old",
    default=False,
    show_default=True,
    help="Usuwaj wyłączone (disabled) rewizje pakietów snap",
)
@click.option(
    "--docker-build-cache/--no-docker-build-cache",
    "clean_docker_build_cache",
    default=True,
    show_default=True,
    help="Czyść wyłącznie nieużywany cache budowania Dockera starszy niż 7 dni (timeout 30 s)",
)
@click.option(
    "--releases/--no-releases",
    "clean_releases",
    default=True,
    show_default=True,
    help="Usuwaj stare wydania programów (.../releases/<rewizja>), których nic nie wskazuje; 3 najnowsze zostają",
)
@click.option(
    "--free-gb",
    type=click.FloatRange(min=0.0, min_open=True),
    default=None,
    help="Minimalny cel wolnego miejsca w / (domyślnie 5% dysku, min. 10 GB — zgodne z progiem 95% hostguard); raportuj, gdy bezpieczne czyszczenie go nie osiągnie",
)
@click.option(
    "--journal/--no-journal",
    "clean_journal",
    default=True,
    show_default=True,
    help="Ogranicz rozmiar logów systemd journald (vacuum)",
)
@click.option(
    "--syslog/--no-syslog",
    "clean_syslog",
    default=False,
    show_default=True,
    help="Usuń stare rotacje sysloga (/var/log/syslog.[0-9]*) przez sudo -n",
)
@click.option(
    "--services/--no-services",
    "clean_services",
    default=False,
    show_default=True,
    help="Skanuj i czyść także dane usług (Docker/Ollama/npm/cargo)",
)
@click.option(
    "--triage-on-pressure/--no-triage-on-pressure",
    "triage_on_pressure",
    default=False,
    show_default=True,
    help="Zbadaj przyczyny krytycznego zapełnienia / także po osiągnięciu celu wolnego miejsca.",
)
@click.option(
    "--state-retention-on-pressure/--no-state-retention-on-pressure",
    "state_retention_on_pressure",
    default=False,
    show_default=True,
    help="Przy utrzymującej się presji dyskowej po standardowych etapach przytnij dzienne partycje stanu YYYY/MM/DD starsze niż 7 dni",
)
@click.option(
    "--close-idle-apps/--no-close-idle-apps",
    "close_idle_apps",
    default=False,
    show_default=True,
    help="Zamknij bezczynne długodziałające aplikacje GUI zgłoszone przy krytycznym RAM/swap/commit/PSI",
)
@click.option(
    "--preserve-ide",
    "preserve_ide",
    is_flag=True,
    default=False,
    help=(
        "Profil chroniący stan IDE: wyłącza cache JetBrains, user-cache, "
        "build-cache, projects-old i kosz, ale zostawia czyszczenie usług "
        "(Docker/Ollama/apt itp.)"
    ),
)
@click.option(
    "--retention",
    default="24h",
    show_default=True,
    help="Retencja dla czyszczenia /tmp (np. 24h, 12h, 1d, 7d)",
)
@click.option(
    "--modules",
    "-M",
    default=None,
    help="Moduły diagnostyczne (domyślnie szybki zestaw)",
)
@click.option(
    "--max-fixes",
    default=MAX_FIXES_DEFAULT,
    show_default=True,
    help="Maksymalna liczba napraw w sesji",
)
@click.option(
    "--json",
    "json_output",
    is_flag=True,
    default=False,
    help="Zwróć wynik w formacie JSON",
)
@click.option("--output", "-o", default=None, help="Zapisz raport sesji do pliku JSON")
def auto_cmd(
    provider,
    token,
    model,
    no_banner,
    dry_run,
    yes,
    no_llm,
    disc,
    clean_tmp,
    clean_user_cache,
    clean_trash,
    clean_thumbnails,
    clean_jetbrains,
    clean_build_cache,
    clean_state_old,
    clean_projects_old,
    clean_snap_old,
    clean_docker_build_cache,
    clean_releases,
    free_gb,
    clean_journal,
    clean_syslog,
    clean_services,
    triage_on_pressure,
    state_retention_on_pressure,
    close_idle_apps,
    preserve_ide,
    retention,
    modules,
    max_fixes,
    json_output,
    output,
) -> None:
    """
    Autonomiczna diagnostyka, naprawa i zwalnianie miejsca na dysku (bez LLM).

    \b
    Działa od razu bez klucza API i bez konfiguracji LLM:
      1. Szybki snapshot stanu systemu (CPU, RAM, dysk)
      2. Bezpieczne zwalnianie miejsca na dysku (/tmp, ~/.cache, build-cache, journald, kosz, miniatury, cache IDE)
      3. Deterministyczne naprawy znanych problemów z wtyczek diagnostycznych
      4. Podsumowanie odzyskanego miejsca i wykonanych akcji

    \b
    Przykłady:
      fixos auto                      # pełne autonomiczne czyszczenie i naprawa bez LLM
      fixos auto --dry-run            # podgląd akcji bez usuwania plików
      fixos auto --retention 12h      # czyść /tmp starsze niż 12 godzin
      fixos auto --services           # dołącz skanowanie usług (Docker/npm/cargo)
      fixos auto --preserve-ide       # chroń stan IDE, ale czyść bezpieczne usługi
      fixos auto --json               # wynik maszynowy JSON
    """
    import math
    import os
    import shutil

    if free_gb is not None and not math.isfinite(free_gb):
        raise click.BadParameter("Cel musi być skończoną liczbą dodatnią", param_hint="--free-gb")

    if preserve_ide:
        from click.core import ParameterSource

        ctx = click.get_current_context(silent=True)
        explicit = {
            name
            for name in PRESERVE_IDE_OVERRIDES
            if ctx is not None
            and ctx.get_parameter_source(name) == ParameterSource.COMMANDLINE
        }
        normalized = apply_preserve_ide_profile(
            {
                "clean_jetbrains": clean_jetbrains,
                "clean_user_cache": clean_user_cache,
                "clean_build_cache": clean_build_cache,
                "clean_projects_old": clean_projects_old,
                "clean_trash": clean_trash,
                "clean_services": clean_services,
            },
            explicit,
        )
        clean_jetbrains = normalized["clean_jetbrains"]
        clean_user_cache = normalized["clean_user_cache"]
        clean_build_cache = normalized["clean_build_cache"]
        clean_projects_old = normalized["clean_projects_old"]
        clean_trash = normalized["clean_trash"]
        clean_services = normalized["clean_services"]

    from fixos.cli._auto_cleanup import (
        cleanup_additional_caches,
        cleanup_docker_builder,
        collect_unresolved_pressure_triage,
        preview_disk_candidates,
    )
    from fixos.cli._cleanup_space import (
        _cleanup_build_caches,
        _cleanup_jetbrains,
        _cleanup_journal,
        _cleanup_snap_old,
        _cleanup_syslog,
        _cleanup_thumbnails,
        _cleanup_tmp,
        _cleanup_trash,
        _cleanup_user_cache,
        parse_retention_days,
    )
    from fixos.cli._cleanup_utils import _format_bytes
    from fixos.constants import PROJECT_SCAN_STALE_DAYS
    from fixos.diagnostics.memory_candidates import (
        capture_memory_snapshot,
        has_critical_memory_pressure,
    )
    from fixos.diagnostics.quick_snapshot import collect_quick_snapshot
    from fixos.diagnostics.urtlog_emit import emit_cleanup_summary

    if not no_banner and not json_output:
        click.echo(click.style(BANNER, fg="cyan"))
        click.echo(
            click.style(
                "⚡ FIXOS AUTO — autonomiczna naprawa i zwalnianie miejsca (bez LLM)",
                fg="cyan",
                bold=True,
            )
        )

    before_usage = shutil.disk_usage("/")
    before_free_bytes = before_usage.free
    before_memory = capture_memory_snapshot()
    tmp_separate_mount = False
    before_tmp_free_bytes = 0
    try:
        if Path("/tmp").is_dir() and os.stat("/").st_dev != os.stat("/tmp").st_dev:
            tmp_separate_mount = True
            before_tmp_free_bytes = shutil.disk_usage("/tmp").free
    except OSError:
        tmp_separate_mount = False

    quick_snapshot = collect_quick_snapshot()
    memory_pressure_critical = has_critical_memory_pressure(quick_snapshot)

    if not json_output:
        from fixos.cli.quick_cmd import render_quick_snapshot

        render_quick_snapshot(quick_snapshot, compact=True)
        click.echo(
            click.style(
                f"Wolne miejsce przed uruchomieniem (/): {_format_bytes(before_free_bytes)}",
                fg="yellow",
            )
        )

    tmp_days = parse_retention_days(retention, default_days=1.0)
    steps_executed: list[str] = []
    service_scan_warnings: list[str] = []
    default_target_used = free_gb is None
    if default_target_used:
        # Align the default target with the hostguard 5% storage floor (no 50 GB cap)
        # using the already-captured root disk capacity so we do not re-query disk_usage.
        free_gb = default_free_target_gb("/", total_disk_bytes=before_usage.total)
    target_free_bytes = math.ceil(free_gb * 1024**3)
    current_free_bytes = before_free_bytes
    before_disk_pressure = (
        before_usage.total > 0
        and (before_usage.total - before_free_bytes) * 100
        >= before_usage.total * DISK_USAGE_CRITICAL
    )

    def needs_cleanup() -> bool:
        # A dry run previews the selected stages even when the target is met.
        # When using the default target, never skip while / is at >= DISK_USAGE_CRITICAL (95%).
        if dry_run:
            return True
        if current_free_bytes < target_free_bytes:
            return True
        return (
            default_target_used
            and before_usage.total > 0
            and (before_usage.total - current_free_bytes) * 100
            >= before_usage.total * DISK_USAGE_CRITICAL
        )

    # A real run skips every disk stage when the target is already met; say so,
    # so a preview listing stages is never mistaken for work that will happen.
    cleanup_skipped_reason = (
        "target_met"
        if disc
        and before_free_bytes >= target_free_bytes
        and not (default_target_used and before_disk_pressure)
        else None
    )
    if cleanup_skipped_reason and not json_output:
        click.echo(
            click.style(
                f"Cel wolnego miejsca {_format_bytes(target_free_bytes)} jest już "
                f"osiągnięty ({_format_bytes(before_free_bytes)} wolne): "
                + (
                    "podgląd pokazuje etapy, ale prawdziwe uruchomienie je pominie. "
                    if dry_run
                    else "czyszczenie dysku pominięte. "
                )
                + "Podnieś --free-gb, aby je wymusić.",
                fg="yellow",
            )
        )

    def refresh_free_bytes() -> None:
        nonlocal current_free_bytes
        if not dry_run:
            current_free_bytes = shutil.disk_usage("/").free

    disk_candidates: dict[str, Any] = {"removable": [], "protected_active": []}
    if disc and clean_user_cache and (dry_run or json_output or output):
        # Read-only preview taken before any cleanup stage runs.
        disk_candidates = preview_disk_candidates()

    memory_scan: dict[str, Any] = {
        "top_processes": [],
        "candidates": [],
        "estimated_reclaimable_bytes": 0,
    }
    memory_close_result: dict[str, Any] = {
        "dry_run": dry_run,
        "planned": [],
        "closed": [],
        "failed": [],
        "success": True,
    }

    from contextlib import nullcontext, redirect_stdout

    with redirect_stdout(sys.stderr) if json_output else nullcontext():
        if disc:
            if clean_tmp and needs_cleanup():
                if not json_output:
                    click.echo(
                        click.style(
                            f"\n[1/7] Czyszczenie /tmp (retencja: {retention})...",
                            fg="cyan",
                            bold=True,
                        )
                    )
                _cleanup_tmp(
                    json_output=False,
                    dry_run=dry_run,
                    list_only=False,
                    yes=yes,
                    days=tmp_days,
                )
                steps_executed.append("tmp")
                refresh_free_bytes()

            if clean_user_cache and needs_cleanup():
                if not json_output:
                    click.echo(
                        click.style(
                            "\n[2/7] Czyszczenie bezpiecznych cache w ~/.cache...",
                            fg="cyan",
                            bold=True,
                        )
                    )
                _cleanup_user_cache(
                    json_output=False,
                    dry_run=dry_run,
                    list_only=False,
                    yes=yes,
                )
                steps_executed.append("user-cache")
                refresh_free_bytes()
                if needs_cleanup():
                    cleanup_additional_caches(dry_run=dry_run, yes=yes)
                    steps_executed.append("additional-cache")
                    refresh_free_bytes()

            if clean_jetbrains and needs_cleanup():
                if not json_output:
                    click.echo(
                        click.style(
                            "\n[3/7] Czyszczenie starych kanałów i cache JetBrains...",
                            fg="cyan",
                            bold=True,
                        )
                    )
                _cleanup_jetbrains(
                    json_output=False,
                    dry_run=dry_run,
                    list_only=False,
                    yes=yes,
                )
                steps_executed.append("jetbrains")
                refresh_free_bytes()

            if (clean_build_cache or clean_state_old or clean_projects_old) and needs_cleanup():
                if not json_output:
                    parts: list[str] = []
                    if clean_build_cache:
                        parts.append("cache kompilacji")
                    if clean_state_old:
                        parts.append("danych stanu")
                    if clean_projects_old:
                        parts.append("nieużywanych projektów (> 7 dni)")
                    click.echo(
                        click.style(
                            f"\n[4/7] Czyszczenie {', '.join(parts)}...",
                            fg="cyan",
                            bold=True,
                        )
                    )
                _cleanup_build_caches(
                    json_output=False,
                    dry_run=dry_run,
                    list_only=False,
                    yes=yes,
                    include_build_cache=clean_build_cache,
                    clean_state_old=clean_state_old,
                    clean_projects_old=clean_projects_old,
                    stale_days=PROJECT_SCAN_STALE_DAYS,
                )
                if clean_build_cache:
                    steps_executed.append("build-cache")
                if clean_state_old:
                    steps_executed.append("state-old")
                if clean_projects_old:
                    steps_executed.append("projects-old")
                refresh_free_bytes()

            if clean_docker_build_cache and needs_cleanup():
                if not json_output:
                    click.echo("\n[+] Nieużywany cache budowania Dockera (retencja: 7 dni)...")
                cleanup_docker_builder(dry_run=dry_run, yes=yes)
                steps_executed.append("docker-build-cache")
                refresh_free_bytes()

            if clean_releases and needs_cleanup():
                from fixos.cli._cleanup_releases import cleanup_superseded_releases

                if not json_output:
                    click.echo("\n[+] Stare wydania programów, których nic nie wskazuje (> 30 dni)...")
                cleanup_superseded_releases(dry_run=dry_run, yes=yes)
                steps_executed.append("releases-old")
                refresh_free_bytes()

            if (clean_snap_old or (clean_services and shutil.which("snap"))) and needs_cleanup():
                if not json_output:
                    click.echo(
                        click.style(
                            "\n[+] Czyszczenie wyłączonych rewizji snap...",
                            fg="cyan",
                            bold=True,
                        )
                    )
                _cleanup_snap_old(
                    json_output=False,
                    dry_run=dry_run,
                    list_only=False,
                    yes=yes,
                )
                steps_executed.append("snap-old")
                refresh_free_bytes()

            if clean_journal and needs_cleanup():
                if not json_output:
                    click.echo(
                        click.style(
                            "\n[5/7] Ograniczanie rozmiaru logów systemd journald...",
                            fg="cyan",
                            bold=True,
                        )
                    )
                _cleanup_journal(
                    json_output=False,
                    dry_run=dry_run,
                    list_only=False,
                    yes=yes,
                )
                steps_executed.append("journal")
                refresh_free_bytes()

            if clean_syslog and needs_cleanup():
                if not json_output:
                    click.echo(
                        click.style(
                            "\n[+] Czyszczenie starych rotacji sysloga...",
                            fg="cyan",
                            bold=True,
                        )
                    )
                _cleanup_syslog(
                    json_output=False,
                    dry_run=dry_run,
                    list_only=False,
                    yes=yes,
                )
                steps_executed.append("syslog")
                refresh_free_bytes()

            if clean_trash and needs_cleanup():
                if not json_output:
                    click.echo(
                        click.style(
                            "\n[6/7] Czyszczenie kosza (~/.local/share/Trash)...",
                            fg="cyan",
                            bold=True,
                        )
                    )
                _cleanup_trash(
                    json_output=False,
                    dry_run=dry_run,
                    list_only=False,
                    yes=yes,
                )
                steps_executed.append("trash")
                refresh_free_bytes()

            if clean_thumbnails and needs_cleanup():
                if not json_output:
                    click.echo(
                        click.style(
                            "\n[7/7] Czyszczenie miniaturek (~/.cache/thumbnails)...",
                            fg="cyan",
                            bold=True,
                        )
                    )
                _cleanup_thumbnails(
                    json_output=False,
                    dry_run=dry_run,
                    list_only=False,
                    yes=yes,
                )
                steps_executed.append("thumbnails")
                refresh_free_bytes()

            if clean_services and needs_cleanup():
                from fixos.cli.cleanup_cmd import _execute_yes_cleanup
                from fixos.diagnostics.service_scanner import ServiceDataScanner

                if not json_output:
                    click.echo(
                        click.style(
                            "\n[+] Skanowanie i czyszczenie bezpiecznych danych usług...",
                            fg="cyan",
                            bold=True,
                        )
                    )
                scanner = ServiceDataScanner()
                plan = scanner.get_cleanup_plan()
                for warning in plan.get("warnings") or []:
                    text = str(warning).strip()
                    if not text:
                        continue
                    if text not in service_scan_warnings:
                        service_scan_warnings.append(text)
                    if not json_output:
                        click.echo(click.style(f"⚠️  {text}", fg="yellow", bold=True))
                _execute_yes_cleanup(plan, scanner, dry_run=dry_run)
                steps_executed.append("services")
                refresh_free_bytes()

            if state_retention_on_pressure and not clean_state_old and needs_cleanup():
                from fixos.diagnostics.state_retention import (
                    remove_old_partitions,
                    scan_state_retention,
                )

                if not json_output:
                    click.echo(
                        click.style(
                            "\n[+] Eskalacja przy presji: retencja partycji stanu YYYY/MM/DD (> 7 dni)...",
                            fg="cyan",
                            bold=True,
                        )
                    )
                for store in scan_state_retention(7):
                    if not dry_run and yes:
                        remove_old_partitions(store)
                steps_executed.append("state-retention-pressure")
                refresh_free_bytes()

        if memory_pressure_critical or close_idle_apps:
            cleaner = _build_memory_cleaner()
            memory_scan = cleaner.scan_memory()
            top_processes = memory_scan.get("top_processes", [])
            memory_candidates = memory_scan.get("candidates", [])
            if not json_output:
                if top_processes:
                    click.echo(
                        click.style(
                            "\n[+] Procesy według pamięci (RSS + VmSwap):",
                            fg="cyan",
                            bold=True,
                        )
                    )
                    for entry in top_processes:
                        click.echo(_format_memory_rank_line(entry, _format_bytes))
                if memory_candidates:
                    click.echo(
                        click.style(
                            "\n[+] Bezczynne aplikacje GUI (kandydaci opt-in do zamknięcia):",
                            fg="yellow",
                            bold=True,
                        )
                    )
                    for candidate in memory_candidates:
                        click.echo(
                            f"    • {candidate['name']} (PID {candidate['root_pid']}, "
                            f"start {candidate['started_at']}): "
                            f"RSS {_format_bytes(candidate['rss_bytes'])} + "
                            f"VmSwap {_format_bytes(candidate['vmswap_bytes'])} = "
                            f"{_format_bytes(candidate['reclaimable_memory_bytes'])} "
                            f"(wiek {candidate['age_hours']:.1f}h, bezczynny {candidate['idle_hours']:.1f}h, "
                            f"CPU {candidate['cpu_percent']:.1f}%)"
                        )
                    if not close_idle_apps and yes:
                        click.echo(
                            click.style(
                                "  Podpowiedź: procesy nie są zamykane automatycznie; "
                                "użyj --close-idle-apps lub --interactive, aby zamknąć wybrane aplikacje.",
                                fg="yellow",
                            )
                        )
                elif memory_pressure_critical:
                    click.echo(
                        "\n[+] Brak bezpiecznych, bezczynnych aplikacji GUI kwalifikujących się do zamknięcia."
                    )

            selected_identities: list[tuple[int, float]] = []
            if close_idle_apps:
                selected_identities = [
                    (int(item["root_pid"]), float(item["create_time"]))
                    for item in memory_candidates
                ]
            elif (
                (not yes)
                and (not json_output)
                and (not dry_run)
                and _is_interactive_terminal()
                and memory_candidates
            ):
                for candidate in memory_candidates:
                    if click.confirm(
                        f"Zamknąć bezczynną aplikację {candidate['name']} "
                        f"(PID {candidate['root_pid']}, start {candidate['started_at']}, "
                        f"zwolni ~{_format_bytes(candidate['reclaimable_memory_bytes'])})?",
                        default=False,
                    ):
                        selected_identities.append(
                            (int(candidate["root_pid"]), float(candidate["create_time"]))
                        )

            if selected_identities:
                memory_close_result = cleaner.close_candidates(
                    process_identities=selected_identities,
                    apply=not dry_run,
                    force=False,
                )
                if memory_close_result["closed"] or (
                    dry_run and close_idle_apps and memory_close_result["planned"]
                ):
                    steps_executed.append("idle-apps")

    cfg = FixOsConfig.load(
        provider=provider,
        api_key=token,
        model=model,
        agent_mode="autonomous",
        show_anonymized_data=False,
    )
    use_llm = (not no_llm) and bool(cfg.api_key)
    if not use_llm and hasattr(cfg, "gemini_transport"):
        cfg.gemini_transport = "openai"

    diagnostics_data: dict[str, Any] = {"quick": quick_snapshot}
    if modules:
        from fixos.diagnostics import get_full_diagnostics

        diagnostics_data.update(get_full_diagnostics(modules.split(",")))

    if max_fixes <= 0:
        report = AgentReport()
    else:
        with redirect_stdout(sys.stderr) if json_output else nullcontext():
            report = run_autonomous_session(
                diagnostics=diagnostics_data,
                config=cfg,
                show_data=False,
                max_fixes=max_fixes,
                auto_confirm=yes,
                use_llm=use_llm,
                dry_run=dry_run,
            )

    after_usage = shutil.disk_usage("/")
    after_free_bytes = after_usage.free
    after_memory = capture_memory_snapshot()
    ran_actions = not dry_run and bool(steps_executed or report.fixes_applied)
    root_freed_bytes = max(0, after_free_bytes - before_free_bytes) if ran_actions else 0
    tmp_freed_bytes = 0
    if tmp_separate_mount and ran_actions:
        try:
            tmp_freed_bytes = max(0, shutil.disk_usage("/tmp").free - before_tmp_free_bytes)
        except OSError:
            tmp_freed_bytes = 0
    # /tmp may be tmpfs: its free-space increase must never inflate disk recovery.
    freed_bytes = root_freed_bytes
    goal_reached = after_free_bytes >= target_free_bytes
    disk_pressure_remaining = (
        after_usage.total > 0
        and (after_usage.total - after_free_bytes) * 100 >= after_usage.total * DISK_USAGE_CRITICAL
    )
    unresolved_pressure_triage: dict[str, Any] | None = None
    if disc and triage_on_pressure and (not dry_run) and disk_pressure_remaining:
        unresolved_pressure_triage = collect_unresolved_pressure_triage()
    urtlog_emitted = emit_cleanup_summary(
        mode="llm" if use_llm else "heuristic_no_llm",
        reclaimed_bytes=freed_bytes,
        steps=steps_executed,
        dry_run=dry_run,
        errors=["disk_pressure_remaining"] if (not dry_run and disk_pressure_remaining) else [],
        metadata={
            "goal_reached": goal_reached,
            "disk_pressure_remaining": disk_pressure_remaining,
            "disk_free_after_bytes": after_free_bytes,
            "fixes_applied": len(report.fixes_applied),
        },
    )
    ram_available_delta_bytes = (
        0
        if dry_run
        else int(
            after_memory["ram_available_bytes"] - before_memory["ram_available_bytes"]
        )
    )
    swap_freed_bytes = (
        0
        if dry_run
        else max(
            0, int(before_memory["swap_used_bytes"] - after_memory["swap_used_bytes"])
        )
    )

    summary_payload = {
        "status": "dry_run" if dry_run else (
            "disk_pressure_remaining" if disk_pressure_remaining else
            "goal_unmet" if not goal_reached else "ok"
        ),
        "mode": "llm" if use_llm else "heuristic_no_llm",
        "steps_executed": steps_executed,
        "service_scan_warnings": service_scan_warnings,
        "fixes_applied": len(report.fixes_applied),
        "problems_found": len(report.problems_found),
        "problems": [str(problem) for problem in report.problems_found],
        "cleanup_skipped_reason": cleanup_skipped_reason,
        "disk_free_before_bytes": before_free_bytes,
        "disk_free_after_bytes": after_free_bytes,
        "disk_freed_bytes": freed_bytes,
        "root_freed_bytes": root_freed_bytes,
        "tmp_freed_bytes": tmp_freed_bytes,
        "target_free_bytes": target_free_bytes,
        "goal_reached": goal_reached,
        "disk_pressure_remaining": disk_pressure_remaining,
        "disk_free_before_human": _format_bytes(before_free_bytes),
        "disk_free_after_human": _format_bytes(after_free_bytes),
        "disk_freed_human": _format_bytes(freed_bytes),
        "memory_pressure_critical": memory_pressure_critical,
        "memory_available_before_bytes": before_memory["ram_available_bytes"],
        "memory_available_after_bytes": after_memory["ram_available_bytes"],
        "memory_available_delta_bytes": ram_available_delta_bytes,
        "memory_available_before_human": _format_bytes(
            before_memory["ram_available_bytes"]
        ),
        "memory_available_after_human": _format_bytes(
            after_memory["ram_available_bytes"]
        ),
        "swap_total_bytes": after_memory["swap_total_bytes"],
        "swap_used_before_bytes": before_memory["swap_used_bytes"],
        "swap_used_after_bytes": after_memory["swap_used_bytes"],
        "swap_freed_bytes": swap_freed_bytes,
        "swap_used_before_human": _format_bytes(before_memory["swap_used_bytes"]),
        "swap_used_after_human": _format_bytes(after_memory["swap_used_bytes"]),
        "disk_candidates": disk_candidates,
        "memory_top_processes": memory_scan.get("top_processes", []),
        "memory_candidates": memory_scan.get("candidates", []),
        "memory_closed_apps": memory_close_result.get("closed", []),
        "memory_close_failed": memory_close_result.get("failed", []),
        "unresolved_pressure_triage": unresolved_pressure_triage,
        "urtlog_emitted": urtlog_emitted,
    }

    if output:
        try:
            Path(output).write_text(
                json.dumps(summary_payload, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )
        except Exception as exc:  # noqa: BLE001
            if not json_output:
                click.echo(click.style(f"Błąd zapisu raportu: {exc}", fg="red"))

    if json_output:
        click.echo(json.dumps(summary_payload, ensure_ascii=False, indent=2, default=str))
        return

    click.echo(click.style("═" * 60, fg="cyan"))
    click.echo(click.style("  PODSUMOWANIE FIXOS AUTO (BEZ LLM)", fg="cyan", bold=True))
    click.echo(click.style("═" * 60, fg="cyan"))
    click.echo(f"  Tryb             : {'LLM' if use_llm else 'Deterministyczny (bez LLM)'}")
    click.echo(f"  Kroki czyszczenia: {', '.join(steps_executed) or 'brak'}")
    click.echo(f"  Akcje agenta     : {len(report.fixes_applied)}")
    click.echo(f"  Wolne przed (/)  : {_format_bytes(before_free_bytes)}")
    click.echo(f"  Wolne po (/)     : {_format_bytes(after_free_bytes)}")
    if tmp_separate_mount and tmp_freed_bytes > 0:
        click.echo(f"  Osobny /tmp      : {_format_bytes(tmp_freed_bytes)} (poza bilansem /)")
    click.echo(f"  Cel wolnego (/)  : {_format_bytes(target_free_bytes)}")
    click.echo(
        f"  RAM dostępny     : {_format_bytes(before_memory['ram_available_bytes'])} -> "
        f"{_format_bytes(after_memory['ram_available_bytes'])}"
    )
    if before_memory["swap_total_bytes"] or after_memory["swap_total_bytes"]:
        click.echo(
            f"  Swap użyty       : {_format_bytes(before_memory['swap_used_bytes'])} -> "
            f"{_format_bytes(after_memory['swap_used_bytes'])}"
        )
    if not dry_run and (disk_pressure_remaining or not goal_reached):
        warning = (
            f"Zapełnienie / nadal wynosi co najmniej {DISK_USAGE_CRITICAL}%."
            if disk_pressure_remaining
            else "Cel wolnego miejsca w / pozostaje nieosiągnięty."
        )
        click.echo(click.style(
            f"  UWAGA: {warning} Sprawdź największe kategorie poleceniem fixos scan --disc.",
            fg="yellow",
        ))
        if unresolved_pressure_triage:
            open_deleted = unresolved_pressure_triage.get("open_deleted_files", 0)
            if open_deleted:
                open_bytes = unresolved_pressure_triage.get("open_deleted_allocated_bytes", 0)
                click.echo(
                    f"  Otwarte usunięte pliki: {open_deleted} ({_format_bytes(open_bytes)})"
                )
            top_groups = unresolved_pressure_triage.get("top_groups") or []
            if top_groups:
                lead = top_groups[0]
                click.echo(
                    f"  Główna grupa: {lead.get('decision')} | {lead.get('kind')} | {lead.get('location')}"
                )
            state_retention = unresolved_pressure_triage.get("state_retention") or {}
            state_status = state_retention.get("status")
            if state_status == "partial":
                reason = state_retention.get("reason") or "budżet wyczerpany"
                click.echo(
                    "  Retencja stanu: obserwacja niepełna "
                    f"({reason}); to nie jest wynik bez kandydatów."
                )
                partial_bytes = int(state_retention.get("reclaimable_bytes", 0))
                if partial_bytes:
                    click.echo(
                        f"  Retencja stanu (częściowa): {_format_bytes(partial_bytes)}"
                    )
            elif state_status == "complete":
                complete_bytes = int(state_retention.get("reclaimable_bytes", 0))
                if complete_bytes:
                    click.echo(
                        f"  Retencja stanu: {_format_bytes(complete_bytes)} do odzyskania (obserwacja pełna)"
                    )
                else:
                    click.echo("  Retencja stanu: brak kandydatów (obserwacja pełna)")
    click.echo(
        click.style(
            f"  Odzyskane miejsce: {_format_bytes(freed_bytes)}",
            fg="green" if freed_bytes > 0 else "yellow",
            bold=True,
        )
    )
    click.echo(click.style("═" * 60, fg="cyan"))


def handle_disk_cleanup_mode(
    disk_analysis: dict[str, Any],
    cfg,
    dry_run: bool,
    interactive: bool,
    json_output: bool,
    llm_fallback: bool,
) -> None:
    """Handle disk cleanup mode with interactive planning"""
    from fixos.interactive.cleanup_planner import CleanupPlanner

    suggestions = disk_analysis.get("suggestions", [])
    if not suggestions:
        click.echo(click.style("Brak sugestii czyszczenia dysku.", fg="green"))
        return

    # Create cleanup plan
    planner = CleanupPlanner()
    plan = planner.create_cleanup_plan(suggestions)

    if json_output:
        click.echo(json.dumps(plan, indent=2, default=str))
        return

    # Display plan summary
    summary = plan["summary"]
    click.echo(click.style("\nPlan czyszczenia dysku:", fg="cyan"))
    click.echo(f"  🔢 Akcje: {summary['total_actions']}")
    click.echo(f"  Miejsce: {summary['total_size_gb']:.1f} GB")
    click.echo(f"  Bezpieczne: {summary['safe_size_gb']:.1f} GB")
    click.echo(f"  📂 Kategorie: {summary['categories_count']}")

    # Show categories
    for category_data in plan["categories"].values():
        info = category_data["info"]
        click.echo(f"\n{info['icon']} {info['name']}:")
        click.echo(f"  📁 Akcje: {category_data['actions_count']}")
        click.echo(f"  Miejsce: {category_data['total_size_gb']:.1f} GB")

        # Show top actions
        for action in category_data["actions"][:3]:
            safe_icon = "✓" if action["safe"] else "!"
            priority_icon = {"critical": "", "high": "", "medium": "", "low": ""}.get(
                action["priority"], ""
            )
            click.echo(
                f"    {safe_icon} {priority_icon} {action['description']} ({action['size_gb']:.1f}GB)"
            )

    # Show recommendations
    recommendations = plan.get("recommendations", [])
    if recommendations:
        click.echo(click.style("\nRekomendacje:", fg="yellow"))
        for rec in recommendations:
            priority_color = {"high": "red", "medium": "yellow", "low": "blue"}.get(
                rec["priority"], "gray"
            )
            click.echo(click.style(f"  🎯 {rec['title']}", fg=priority_color))
            click.echo(f"     {rec['description']}")

    if dry_run:
        click.echo(
            click.style(
                "\nTryb DRY-RUN - żadne akcje nie zostaną wykonane", fg="yellow"
            )
        )
        return

    if interactive:
        selection = planner.interactive_selection(plan)
        click.echo(
            click.style(
                f"\nWybrano {selection['total_selected']} akcji do wykonania",
                fg="green",
            )
        )
        click.echo(
            click.style(
                f"Szacowane miejsce: {selection['estimated_space_gb']:.1f} GB",
                fg="green",
            )
        )

        # Execute selected actions
        execute_cleanup_actions(selection["selected_actions"], cfg, llm_fallback)
    else:
        # Auto-execute safe actions
        safe_actions = [a for a in plan["prioritized_actions"] if a.get("safe", False)]
        if safe_actions:
            click.echo(
                click.style(
                    f"\nAutomatyczne wykonanie {len(safe_actions)} bezpiecznych akcji",
                    fg="blue",
                )
            )
            execute_cleanup_actions(safe_actions, cfg, llm_fallback)
        else:
            click.echo(
                click.style(
                    "\nBrak bezpiecznych akcji do automatycznego wykonania", fg="yellow"
                )
            )


def execute_cleanup_actions(actions: list[dict], cfg, llm_fallback: bool) -> None:
    """Execute cleanup actions with safety checks"""
    from fixos.orchestrator.executor import CommandExecutor

    executor = CommandExecutor(
        default_timeout=60,
        require_confirmation=False,  # Already confirmed
        dry_run=False,
    )

    successful = []
    failed = []

    for i, action in enumerate(actions, 1):
        click.echo(f"\n[{i}/{len(actions)}] {action['description']}")

        # Execute the action
        cmd = action.get("command")
        if not cmd:
            click.echo(click.style("  Brak komendy", fg="yellow"))
            continue

        result = executor.execute_sync(cmd)

        if result.success:
            click.echo(click.style("  OK", fg="green"))
            successful.append(action)
        else:
            click.echo(click.style(f"  Błąd: {result.error}", fg="red"))
            failed.append(action)

    # Summary
    click.echo(click.style("\nPodsumowanie:", fg="cyan"))
    click.echo(f"  Wykonane: {len(successful)}")
    click.echo(f"  Błędy: {len(failed)}")

    if failed and llm_fallback:
        click.echo(click.style("\nPróba naprawy błędów przez LLM...", fg="yellow"))
        try_llm_fallback_for_failures(failed, cfg)


def try_llm_fallback_for_failures(failed_actions, cfg) -> None:
    """Try to fix failed actions using LLM"""
    from fixos.providers.llm import LLMClient

    try:
        llm = LLMClient(cfg)

        failed_desc = "\n".join(
            [
                f"- {a['description']}: {a.get('command', 'brak komendy')}"
                for a in failed_actions
            ]
        )

        prompt = f"""Następujące akcje czyszczenia dysku zakończyńczyły się błędem:
{failed_desc}

Zaproponuj alternatywne komendy lub podejście. Odpowiedz krótko, maksymalnie 3 komendy.
"""
        response = llm.chat(
            [{"role": "user", "content": prompt}], max_tokens=MAX_SEARCH_QUERY_LENGTH
        )
        click.echo(click.style("Sugestie LLM:", fg="cyan"))
        click.echo(response)

    except Exception as e:  # noqa: BLE001
        click.echo(click.style(f"Błąd LLM fallback: {e}", fg="red"))
