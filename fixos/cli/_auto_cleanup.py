"""Additional regenerable leaf caches; never scan personal directories."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import click

from fixos.diagnostics import browser_scratch
from fixos.diagnostics.docker_image_refs import ImageRefsUnknown, image_prune_args

# Keep installations, local repositories, model weights and application state out.
_CACHE_PATHS = (
    ".npm/_npx",
    ".npm/_logs",
    ".ccache",
    ".nv/ComputeCache",
    ".cargo/registry/cache",
    ".cache/uv",
    ".cache/pip",
    ".cache/pre-commit",
    ".cache/yarn",
    ".cache/pnpm",
    ".cache/pypoetry/cache",
    ".cache/pypoetry/artifacts",
    ".cache/Google/Chrome/Default/Cache",
    ".cache/go-build",
    ".cache/ruff",
    ".cache/mypy",
    ".cache/Flake8",
    ".cache/black",
    ".cache/subactor-search",
    ".cache/virt-builder",
    ".cache/tree-sitter-language-pack",
)
_BROWSERS = ("google-chrome", "chromium", "BraveSoftware/Brave-Browser")
_BROWSER_LEAVES = ("Cache", "Code Cache", "GPUCache", "DawnCache", "ShaderCache")
_PROTECTED_DOCKER_TOKENS = frozenset(
    {
        "approved",
        "parent",
        "sandbox",
        "base",
        "latest",
        "stable",
        "release",
        "runtime",
        "pinned",
    }
)
BROWSER_SCRATCH = "google-chrome-headless/scoped_dir*"
_TOKEN_SPLIT_RE = re.compile(r"[/:\-_.]+")


def cache_path_allowed(home: Path, path: Path) -> bool:
    """Reject symlinked ancestors, nested mounts and paths outside this home.

    Symlinks *inside* a cache are unlinked by rmtree, never followed. A mount
    inside a cache must instead protect the entire candidate.
    """
    try:
        relative = path.relative_to(home)
        current = home
        for part in relative.parts:
            current = current / part
            if current.is_symlink() or current.is_mount():
                return False
        if not path.is_dir():
            return False
        device = path.stat().st_dev
        for parent, dirs, _ in os.walk(
            path, followlinks=False, onerror=_raise_os_error
        ):
            for name in dirs:
                child = Path(parent) / name
                if not child.is_symlink() and (
                    child.is_mount() or child.stat().st_dev != device
                ):
                    return False
        return True
    except (OSError, ValueError):
        return False


def _raise_os_error(error: OSError) -> None:
    raise error


MAX_PROC_SCAN = 20000
_PROC_LINKS = ("cwd", "exe")


def _inside(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def active_cache_paths(paths: list[Path], proc: Path = Path("/proc")) -> set[Path]:
    """Candidate caches that a live process is using right now (read-only).

    A cache counts as active when a process has its working directory or
    executable inside it, or names it on its command line. Age alone never
    proves that a cache is idle. Unreadable processes are ignored; the scan is
    bounded and never follows or modifies anything.
    """
    if not paths:
        return set()
    active: set[Path] = set()
    try:
        entries = [e for e in proc.iterdir() if e.name.isdigit()][:MAX_PROC_SCAN]
    except OSError:
        return active
    for entry in entries:
        observed: list[Path] = []
        for name in _PROC_LINKS:
            try:
                observed.append(Path(os.readlink(entry / name)))
            except OSError:
                continue
        try:
            raw = (entry / "cmdline").read_bytes()
        except OSError:
            raw = b""
        arguments = raw.replace(b"\0", b" ").decode("utf-8", "replace")
        for path in paths:
            if path in active:
                continue
            if any(_inside(item, path) for item in observed) or str(path) in arguments:
                active.add(path)
    return active


def _cache_paths(home: Path) -> list[Path]:
    paths = [home / relative for relative in _CACHE_PATHS]
    for browser in _BROWSERS:
        root = home / ".cache" / browser
        # Only cache roots, never ~/.config or browser profile databases.
        if root.is_symlink():
            continue
        try:
            profiles = [
                p
                for p in root.iterdir()
                if p.name == "Default" or p.name.startswith("Profile ")
            ]
        except OSError:
            profiles = []
        for profile in [root, *profiles]:
            paths.extend(profile / leaf for leaf in _BROWSER_LEAVES)
    return sorted({p for p in paths if cache_path_allowed(home, p)})


def _scan_cache_candidates(
    home: Path, proc: Path
) -> tuple[list[dict], list[dict]]:
    from fixos.cli._cleanup_space import _dir_sizes

    paths = _cache_paths(home)
    sizes = _dir_sizes(paths)
    in_use = active_cache_paths(paths, proc)
    removable: list[dict] = []
    protected: list[dict] = []
    for p in paths:
        size = sizes.get(str(p), 0)
        if size <= 0:
            continue
        entry = {
            "path": p,
            "description": f"~/{p.relative_to(home)}",
            "size_bytes": size,
            "note": "regenerowalny cache",
        }
        if p in in_use:
            protected.append({**entry, "note": "w użyciu", "reason": "active_process"})
        else:
            removable.append(entry)
    profiles = browser_scratch.scan(home, proc=proc)
    if profiles:
        # One row for all of them: a host can have thousands.
        removable.append(
            {
                "path": BROWSER_SCRATCH,
                "description": f"porzucone profile Chrome bez okna ({len(profiles)})",
                "size_bytes": sum(item["size_bytes"] for item in profiles),
                "note": "nieużywane od doby, bez haseł i ciasteczek",
            }
        )
    return removable, protected


def _remove_browser_scratch(home: Path) -> None:
    removed, freed, errors = browser_scratch.remove(home)
    click.echo(f"  {BROWSER_SCRATCH}: usunięto {removed} katalogów, {freed / 10**9:.1f} GB")
    for error in errors[:5]:
        click.echo(f"  pominięto ({error})")
    if len(errors) > 5:
        click.echo(f"  … i {len(errors) - 5} innych błędów")


def additional_cache_candidates(
    home: Path | None = None, *, proc: Path = Path("/proc")
) -> list[dict]:
    """Regenerable caches that no live process is using."""
    return _scan_cache_candidates(home or Path.home(), proc)[0]


def preview_disk_candidates(
    home: Path | None = None, *, proc: Path = Path("/proc")
) -> dict:
    """JSON-serializable preview of what ``fixos auto`` would select; deletes nothing."""
    home = home or Path.home()
    removable, protected = _scan_cache_candidates(home, proc)

    def plain(items: list[dict]) -> list[dict]:
        return [{**item, "path": str(item["path"])} for item in items]

    return {"removable": plain(removable), "protected_active": plain(protected)}


def cleanup_additional_caches(*, dry_run: bool, yes: bool) -> None:
    from fixos.cli._cleanup_space import (
        _choose,
        _confirm_remove,
        _display_candidates,
        _show_dry_run_commands,
    )

    home = Path.home()
    candidates = additional_cache_candidates(home)
    if not candidates:
        return
    _display_candidates("DODATKOWE CACHE (bez danych użytkownika):", candidates)
    selected = (
        list(range(len(candidates)))
        if yes
        else _choose(candidates, "Numery cache do usunięcia")
    )
    if dry_run:
        _show_dry_run_commands(
            [
                ["rm", "-rf", str(candidates[i]["path"])]
                for i in selected
                if candidates[i]["path"] != BROWSER_SCRATCH
            ]
        )
        return
    if not selected or (not yes and not _confirm_remove()):
        return
    for index in selected:
        path = candidates[index]["path"]
        if path == BROWSER_SCRATCH:
            # Scans again, so a profile that is in use by now stays.
            _remove_browser_scratch(home)
            continue
        # Revalidate immediately before deletion, including all ancestors.
        if not cache_path_allowed(home, path):
            click.echo(f"  {path}: pominięto (zmiana ścieżki lub punkt montowania)")
            continue
        try:
            shutil.rmtree(path)
            click.echo(f"  {path}: usunięto")
        except OSError as error:
            click.echo(f"  {path}: pominięto ({error})")


def is_ephemeral_docker_image_tag(ref: str) -> bool:
    """Return True only for strictly disposable CI/qualification/cache image tags.

    Images carrying protected tokens (approved, parent, sandbox, base, latest,
    stable, release, runtime, pinned) or lacking a repo:tag separator are always
    rejected fail-closed.
    """
    if not ref or ":" not in ref or ref.startswith("<none>:"):
        return False
    repo, _, tag = ref.rpartition(":")
    if not repo or not tag or tag == "<none>":
        return False
    lower_ref = ref.lower()
    lower_repo = repo.lower()
    lower_tag = tag.lower()
    tokens = {tok for tok in _TOKEN_SPLIT_RE.split(lower_ref) if tok}
    if tokens & _PROTECTED_DOCKER_TOKENS:
        return False
    if "unpinned-counterexample" in lower_ref:
        return True
    if lower_repo == "onedev-progress-staged":
        return True
    if lower_repo.endswith("-qualification"):
        return True
    if lower_tag.startswith(("qualify-", "qualification-", "qualified-")):
        return True
    return bool(lower_repo.endswith("-cache") and lower_tag.startswith("continue-"))


def _collect_ephemeral_docker_candidates(timeout: int = 30) -> list[str]:
    """Identify 0-reference ephemeral Docker image tags fail-closed."""
    ps_res = subprocess.run(
        ["docker", "ps", "-a", "--format", "{{.Image}}"],
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )
    if ps_res.returncode != 0:
        return []
    raw_refs = [line.strip() for line in (ps_res.stdout or "").splitlines() if line.strip()]
    used_names: set[str] = set()
    used_ids: set[str] = set()
    to_inspect: list[str] = []
    for ref in raw_refs:
        if ref.startswith("sha256:"):
            digest = ref.split(":", 1)[1]
            used_ids.add(ref)
            used_ids.add(digest)
            used_ids.add(digest[:12])
        else:
            used_names.add(ref)
            if ":" not in ref:
                used_names.add(f"{ref}:latest")
            if re.fullmatch(r"[0-9a-f]{12,64}", ref):
                used_ids.add(ref)
                used_ids.add(ref[:12])
            to_inspect.append(ref)
    if to_inspect:
        unique_refs = sorted(set(to_inspect))
        insp = subprocess.run(
            ["docker", "image", "inspect", "--format", "{{.Id}}", *unique_refs],
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
        if insp.returncode != 0:
            return []
        for line in (insp.stdout or "").splitlines():
            iid = line.strip()
            if not iid:
                continue
            used_ids.add(iid)
            bare = iid.split(":", 1)[1] if iid.startswith("sha256:") else iid
            used_ids.add(bare)
            used_ids.add(bare[:12])

    img_res = subprocess.run(
        [
            "docker",
            "images",
            "--no-trunc",
            "--format",
            "{{.ID}}\t{{.Repository}}:{{.Tag}}",
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )
    if img_res.returncode != 0:
        return []
    candidates: list[str] = []
    seen: set[str] = set()
    for line in (img_res.stdout or "").splitlines():
        if "\t" not in line:
            continue
        image_id, repo_tag = (part.strip() for part in line.split("\t", 1))
        bare_id = image_id.split(":", 1)[1] if image_id.startswith("sha256:") else image_id
        if (
            image_id in used_ids
            or bare_id in used_ids
            or bare_id[:12] in used_ids
            or repo_tag in used_names
        ):
            continue
        if repo_tag not in seen and is_ephemeral_docker_image_tag(repo_tag):
            seen.add(repo_tag)
            candidates.append(repo_tag)
    return candidates


def cleanup_ephemeral_docker_images(
    *, dry_run: bool, yes: bool, timeout: int = 30
) -> list[str]:
    """Remove unused, strictly ephemeral Docker image tags (never volumes or active images)."""
    import shlex

    if not shutil.which("docker") or dry_run:
        return []
    try:
        candidates = _collect_ephemeral_docker_candidates(timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if not candidates:
        return []
    if not yes and not click.confirm(
        f"Usunąć {len(candidates)} tymczasowych nieużywanych obrazów Dockera?"
    ):
        return []
    command = ["docker", "rmi", *candidates]
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, check=False, timeout=timeout
        )
    except (OSError, subprocess.TimeoutExpired):
        click.echo(
            f"Docker ephemeral images: pominięto (timeout lub błąd: {shlex.join(command[:3])})."
        )
        return []
    if result.returncode == 0:
        click.echo(
            f"Docker ephemeral images: usunięto {len(candidates)} nieużywanych obrazów tymczasowych."
        )
        return candidates
    return []


def cleanup_docker_builder(*, dry_run: bool, yes: bool) -> None:
    """Prune dangling Docker images, ephemeral 0-ref tags, and unused build cache."""
    import shlex

    if not shutil.which("docker"):
        return
    dangling_images_cmd = ["docker", "image", "prune", "--force"]
    dangling_builder_cmd = ["docker", "builder", "prune", "--force"]
    retained_builder_cmd = [
        "docker",
        "builder",
        "prune",
        "--all",
        "--force",
        "--filter",
        "until=168h",
    ]
    if dry_run:
        click.echo(f"[DRY-RUN] {shlex.join(dangling_images_cmd)}")
        click.echo(f"[DRY-RUN] {shlex.join(dangling_builder_cmd)}")
        click.echo(f"[DRY-RUN] {shlex.join(retained_builder_cmd)}")
        return
    if not yes and not click.confirm(
        "Usunąć osierocone obrazy Dockera oraz nieużywany cache budowania?"
    ):
        return
    try:
        try:
            image_args, _ = image_prune_args(timeout=30)
        except ImageRefsUnknown as exc:
            click.echo(f"Docker images: pominięto ({exc}).")
            image_args = []
        if image_args:
            img_res = subprocess.run(
                ["docker", *image_args],
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
            if img_res.returncode == 0 and (img_res.stdout or "").strip():
                click.echo(img_res.stdout.strip().splitlines()[-1])
        cleanup_ephemeral_docker_images(dry_run=False, yes=True, timeout=30)
        subprocess.run(
            dangling_builder_cmd, capture_output=True, text=True, check=False, timeout=30
        )
        result = subprocess.run(
            retained_builder_cmd, capture_output=True, text=True, check=False, timeout=30
        )
    except (OSError, subprocess.TimeoutExpired):
        click.echo(
            "Docker build cache: pominięto (niedostępny daemon lub timeout 30 s)."
        )
        return
    if result.returncode:
        click.echo("Docker build cache: pominięto (daemon odmówił wykonania).")
    else:
        click.echo(result.stdout.strip() or "Docker build cache: zakończono.")


def collect_unresolved_pressure_triage(
    root: Path | None = None,
    *,
    state_roots: list[Path] | None = None,
    max_seconds: float = 2.5,
    max_entries: int = 15_000,
    limit: int = 8,
) -> dict:
    """Run a bounded read-only triage snapshot when disk pressure persists after cleanup."""
    from fixos.diagnostics.large_files import analyze_large_files
    from fixos.diagnostics.process_states import summarize_process_states
    from fixos.diagnostics.state_retention import scan_state_retention_bounded

    target = root or Path.home()
    scan_info: dict = {}
    process_probe: dict = {}
    top_groups: list[dict] = []
    try:
        report = analyze_large_files(
            [target],
            max_seconds=max_seconds,
            max_entries=max_entries,
            limit=limit,
        )
        scan_info = report.get("scan") or {}
        process_probe = report.get("process_probe") or {}
        for group in (report.get("groups") or [])[:5]:
            top_groups.append(
                {
                    "decision": group.get("decision"),
                    "kind": group.get("kind"),
                    "location": group.get("location"),
                    "files": group.get("files"),
                    "allocated_bytes": group.get("allocated_bytes"),
                    "reclaim_upper_bound_bytes": group.get("reclaim_upper_bound_bytes"),
                }
            )
    except (OSError, ValueError, AttributeError):
        pass

    effective_state_roots = (
        state_roots
        if state_roots is not None
        else ([target / ".local" / "state", target / ".local" / "share"] if root is not None else None)
    )
    reclaimable_state_stores: list[dict] = []
    reclaimable_state_partition_bytes = 0
    state_retention_status = "unavailable"
    state_retention_entries_scanned = 0
    state_retention_budget_exhausted = False
    state_retention_reason: str | None = None
    try:
        retention = scan_state_retention_bounded(
            7,
            roots=effective_state_roots,
            max_seconds=max_seconds,
            max_entries=max_entries,
        )
        state_retention_status = retention.status
        state_retention_entries_scanned = retention.entries_scanned
        state_retention_budget_exhausted = retention.budget_exhausted
        state_retention_reason = retention.reason
        stores = retention.stores
        for store in stores[:5]:
            reclaimable_state_stores.append(
                {
                    "path": str(store.path),
                    "old_days": len(store.old_days),
                    "reclaimable_bytes": int(store.reclaimable_bytes),
                }
            )
        reclaimable_state_partition_bytes = sum(
            int(store.reclaimable_bytes) for store in stores
        )
    except (OSError, ValueError):
        pass

    try:
        proc_states = summarize_process_states()
    except OSError:
        proc_states = {}

    return {
        "root": str(target),
        "scan_backend": scan_info.get("backend", "unavailable"),
        "scan_status": scan_info.get("status", "unavailable"),
        "entries_scanned": int(scan_info.get("entries_scanned", 0)),
        "unique_large_files": int(scan_info.get("unique_large_files", 0)),
        "open_deleted_files": int(process_probe.get("open_deleted_files", 0)),
        "open_deleted_allocated_bytes": int(
            process_probe.get("open_deleted_allocated_bytes", 0)
        ),
        "top_groups": top_groups,
        "reclaimable_state_partition_bytes": reclaimable_state_partition_bytes,
        "reclaimable_state_stores": reclaimable_state_stores,
        "state_retention": {
            "status": state_retention_status,
            "entries_scanned": state_retention_entries_scanned,
            "budget_exhausted": state_retention_budget_exhausted,
            "reason": state_retention_reason,
            "reclaimable_bytes": reclaimable_state_partition_bytes,
        },
        "uninterruptible_d_count": int(proc_states.get("uninterruptible_d_count", 0)),
        "zombie_count": int(proc_states.get("zombie_count", 0)),
    }
