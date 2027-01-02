"""Target-driven cleanup ladder: reclaim disk until a free-space goal is met.

The NoLimits LIM-STORAGE-001 runbook wants "cleanup until N GB free".
``--threshold-gb`` cannot express that (it filters which *services* are
reported), so this module provides the goal-oriented pieces:

- :func:`free_bytes` — statvfs-based free space of a filesystem.
- :func:`find_stale_release_caches` — compatibility inventory of old persistent
  releases/snapshots. Every entry is protected, regardless of write bits.
- :func:`remove_release_caches` — compatibility guard that never deletes
  persistent deployment/rollback data or counts it as reclaimable space.
- :func:`docker_call` — batched ``docker`` subprocess with a hard timeout so a
  busy daemon skips a tier instead of hanging the whole command.
- :func:`run_free_target_ladder` — generic runner that measures free space
  before and after each tier and stops as soon as the goal is reached.

Nothing here deletes user documents, models, editor data, Docker volumes, or
anything that needs elevated privileges.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from fixos.constants import DISK_USAGE_CRITICAL
from fixos.diagnostics.docker_image_refs import (
    ImageRefsUnknown,
    _container_refs,
    image_prune_args,
)

DEFAULT_FREE_TARGET_GB = 10.0
DEFAULT_FREE_TARGET_PERCENT = float(100 - DISK_USAGE_CRITICAL)
DEFAULT_RELEASE_CACHE_MIN_DAYS = 7.0
DEFAULT_DOCKER_IMAGE_MIN_DAYS = 14.0
DOCKER_CALL_TIMEOUT_SECONDS = 30
DEFAULT_SERVICE_SCAN_TIMEOUT_SECONDS = 30.0
DEFAULT_REPORT_SCAN_TIMEOUT_SECONDS = 30.0
_DOCKER_ID_RE = re.compile(r"[0-9a-f]{12,64}")
_RELEASE_PARENT_NAMES = frozenset({"releases", "release", "snapshots"})


@dataclass
class TierResult:
    """Outcome of one ladder tier."""

    name: str
    attempted: bool = True
    skipped_reason: str | None = None
    bytes_freed: int = 0
    note: str = ""
    estimated_bytes: int | None = None


@dataclass
class LadderReport:
    """Aggregated ladder outcome."""

    goal_bytes: int
    started_free_bytes: int
    ended_free_bytes: int = 0
    tiers: list[TierResult] = field(default_factory=list)

    @property
    def goal_reached(self) -> bool:
        return self.ended_free_bytes >= self.goal_bytes


def free_bytes(path: str | Path = "/") -> int:
    """Return free bytes on the filesystem containing ``path`` (0 on error)."""
    try:
        stat = os.statvfs(str(path))
    except OSError:
        return 0
    return stat.f_bavail * stat.f_frsize


def total_bytes(path: str | Path = "/") -> int:
    """Return total bytes on the filesystem containing ``path`` (0 on error)."""
    try:
        return shutil.disk_usage(str(path)).total
    except OSError:
        return 0


def default_free_target_gb(
    path: str | Path = "/",
    *,
    total_disk_bytes: int | None = None,
    min_gb: float = DEFAULT_FREE_TARGET_GB,
    floor_percent: float = DEFAULT_FREE_TARGET_PERCENT,
) -> float:
    """Return the default free-space target in GiB aligned with the hostguard 5% floor.

    Computes ``max(total * floor_percent / 100 / 1024**3, min_gb)`` with no upper
    cap so large disks (~1.9-2.0 TiB) target ~95-100.6 GiB instead of capping at
    50 GB or 10 GB. Falls back to ``min_gb`` when disk capacity is unavailable.
    """
    if total_disk_bytes is None:
        total_disk_bytes = total_bytes(path)
    if total_disk_bytes <= 0:
        return float(min_gb)
    floor_gb = (total_disk_bytes * (floor_percent / 100.0)) / (1024**3)
    return max(floor_gb, float(min_gb))


def find_stale_release_caches(
    share_root: Path | str | None = None,
    min_days: float = DEFAULT_RELEASE_CACHE_MIN_DAYS,
    *,
    now: float | None = None,
) -> tuple[list[dict], list[dict]]:
    """Return ``([], protected)`` old persistent release/snapshot entries.

    An entry is a directory directly below
    ``<share_root>/<owner>/releases|release|snapshots/`` whose own mtime is
    older than ``min_days`` days. Neither age nor writable mode bits prove that
    immutable deployed releases or rollback snapshots are disposable caches.
    Preserve all of them: partial systemd/process reference discovery cannot
    establish that an unreferenced entry is safe to delete either. The owning
    deployment lifecycle must retire these trees. Do not traverse their payloads
    merely to report protected entries; size_bytes=0 means unmeasured here.
    """
    root = Path(share_root) if share_root is not None else Path.home() / ".local/share"
    now = time.time() if now is None else now
    cutoff = now - min_days * 86400.0
    removable: list[dict] = []
    protected: list[dict] = []
    try:
        owners = sorted(p for p in root.iterdir() if p.is_dir())
    except OSError:
        return removable, protected
    for owner in owners:
        for parent_name in sorted(_RELEASE_PARENT_NAMES):
            parent = owner / parent_name
            if not parent.is_dir():
                continue
            try:
                children = sorted(parent.iterdir())
            except OSError:
                continue
            for child in children:
                try:
                    stat = child.stat(follow_symlinks=False)
                except OSError:
                    continue
                if not os.path.isdir(child) or child.is_symlink():
                    continue
                if stat.st_mtime > cutoff:
                    continue
                entry = {
                    "path": child,
                    "owner": owner.name,
                    "mtime": stat.st_mtime,
                    "size_bytes": 0,
                    "size_measured": False,
                    "reason": "persistent deployment/rollback data",
                }
                protected.append(entry)
    return removable, protected


def remove_release_caches(entries: Iterable[dict], *, dry_run: bool = False) -> int:
    """Preserve persistent releases/snapshots; always return zero bytes.

    Retained for compatibility with callers holding a precomputed cleanup plan.
    Reject every candidate, including stale or forged writable entries, without
    inspecting or deleting its path. Dry-run must not promise this space either.
    """
    return 0


def docker_call(
    args: list[str], timeout: int = DOCKER_CALL_TIMEOUT_SECONDS
) -> tuple[bool, str]:
    """Run ``docker <args>`` with a hard timeout.

    Returns ``(ok, output)``. A missing binary, a timeout or a non-zero exit
    is a skipped tier, never a crash of the whole ladder.
    """
    try:
        completed = subprocess.run(
            ["docker", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError:
        return False, "docker not available"
    except subprocess.TimeoutExpired:
        return False, f"docker {args[0]} timed out after {timeout}s (busy daemon)"
    output = (completed.stdout or "") + (completed.stderr or "")
    return completed.returncode == 0, output.strip()


def _docker_used_image_refs(timeout: int) -> tuple[set[str], set[str]] | None:
    """Return ``(used_ids, used_names)`` from one cheap ``ps -a`` call.

    Container→image resolution via ``docker inspect`` races with the daemon
    on busy hosts (containers vanish mid-chunk); ``ps --format {{.Image}}``
    already carries the reference (``repo:tag`` or ``sha256:…``).
    """
    ok, out = docker_call(["ps", "-a", "--format", "{{.Image}}"], timeout)
    if not ok:
        return None
    used_ids: set[str] = set()
    used_names: set[str] = set()
    for line in out.splitlines():
        ref = line.strip()
        if not ref:
            continue
        if ref.startswith("sha256:"):
            used_ids.add(ref.split(":", 1)[1])
        else:
            used_names.add(ref)
    return used_ids, used_names


def docker_prune_dangling(
    timeout: int = DOCKER_CALL_TIMEOUT_SECONDS, *, dry_run: bool = False
) -> TierResult:
    """Prune dangling images, dangling build cache, and old build cache (no volumes)."""
    if dry_run:
        ok, out = docker_call(
            ["images", "--no-trunc", "-f", "dangling=true", "--format", "{{.ID}}\t{{.Size}}"],
            timeout,
        )
        if not ok:
            return TierResult("docker-dangling", attempted=False, skipped_reason=out)
        total = 0
        count = 0
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) == 2:
                total += _parse_docker_size_bytes(parts[1])
                count += 1
        if not count:
            return TierResult("docker-dangling", note="szacunkowo: brak wiszących obrazów")
        return TierResult(
            "docker-dangling",
            note=f"szacunkowo ~{total / 1000**3:.2f} GB wiszących obrazów ({count} szt.)",
            estimated_bytes=total,
        )
    try:
        args, kept = image_prune_args(timeout=timeout)
    except ImageRefsUnknown as exc:
        return TierResult("docker-dangling", attempted=False, skipped_reason=str(exc))
    if args:
        ok, out = docker_call(args, timeout)
        if not ok and not kept:
            return TierResult("docker-dangling", attempted=False, skipped_reason=out)
    docker_call(["builder", "prune", "-f"], timeout)
    ok_cache, out_cache = docker_call(
        ["builder", "prune", "-f", "--filter", "until=168h"], timeout
    )
    note = out_cache if not ok_cache else ""
    return TierResult("docker-dangling", note=note)


def docker_remove_ephemeral_unused_images(
    timeout: int = DOCKER_CALL_TIMEOUT_SECONDS, *, dry_run: bool = False
) -> TierResult:
    """Remove strictly allowlisted 0-reference ephemeral/qualification Docker images."""
    from fixos.cli._auto_cleanup import is_ephemeral_docker_image_tag

    try:
        used_ids, named = _container_refs(timeout)
    except ImageRefsUnknown as exc:
        return TierResult("docker-ephemeral-images", attempted=False, skipped_reason=str(exc))
    ok, out = docker_call(
        [
            "images",
            "--no-trunc",
            "--format",
            "{{.ID}}\t{{.Repository}}:{{.Tag}}\t{{.Size}}",
        ],
        timeout,
    )
    if not ok:
        return TierResult("docker-ephemeral-images", attempted=False, skipped_reason=out)
    candidates: list[str] = []
    estimated = 0
    seen: set[str] = set()
    for line in out.splitlines():
        parts = [p.strip() for p in line.split("\t")]
        if len(parts) < 2:
            continue
        image_id, repo_tag = parts[0], parts[1]
        # A service may start an image that only its arguments or environment name.
        if image_id in used_ids or image_id in named or repo_tag in named:
            continue
        if repo_tag not in seen and is_ephemeral_docker_image_tag(repo_tag):
            seen.add(repo_tag)
            candidates.append(repo_tag)
            if len(parts) >= 3:
                estimated += _parse_docker_size_bytes(parts[2])
    if not candidates:
        return TierResult("docker-ephemeral-images")
    if dry_run:
        return TierResult(
            "docker-ephemeral-images",
            note=(
                f"szacunkowo ~{estimated / 1000**3:.2f} GB efemerycznych obrazów "
                f"({len(candidates)} szt.)"
            ),
            estimated_bytes=estimated,
        )
    ok_rmi, out_rmi = docker_call(["rmi", *candidates], timeout)
    if not ok_rmi:
        detail = (out_rmi or "docker rmi failed").strip()[:400]
        return TierResult(
            "docker-ephemeral-images",
            attempted=False,
            skipped_reason=detail,
        )
    return TierResult(
        "docker-ephemeral-images", note=f"removed {len(candidates)} ephemeral images"
    )


def _parse_docker_created(value: str) -> float:
    """Return the epoch time of a ``docker images`` ``CreatedAt`` value, 0.0 if unreadable.

    Docker appends a zone name (``+0100 CET``). Only the numeric offset counts.
    """
    parts = value.split()
    for count, fmt in ((3, "%Y-%m-%d %H:%M:%S %z"), (2, "%Y-%m-%d %H:%M:%S")):
        try:
            return datetime.strptime(" ".join(parts[:count]), fmt).timestamp()
        except ValueError:
            continue
    return 0.0


def _docker_image_is_used(
    image_id: str, names: Iterable[str], used_ids: set[str], used_names: set[str]
) -> bool:
    """Match an image against every reference form that ``docker ps`` prints.

    Containers show ``repo:tag``, ``repo`` (meaning ``repo:latest``), a full ID,
    or a short ID once the tag has moved to a newer image.
    """
    bare = image_id.removeprefix("sha256:")
    for ref in (*used_ids, *used_names):
        if _DOCKER_ID_RE.fullmatch(ref) and bare.startswith(ref):
            return True
    return any(
        name in used_names or name.removesuffix(":latest") in used_names
        for name in names
    )


def _parse_docker_size_bytes(raw: str) -> int:
    """Parse a Docker image size token (e.g. ``510MB``, ``1.2GB``) into bytes."""
    text = raw.strip()
    if not text:
        return 0
    num_end = 0
    for idx, ch in enumerate(text):
        if ch.isdigit() or ch == ".":
            num_end = idx + 1
        else:
            break
    if num_end == 0:
        return 0
    try:
        value = float(text[:num_end])
    except ValueError:
        return 0
    unit = text[num_end:].strip().upper()
    multipliers = {
        "": 1,
        "B": 1,
        "KB": 1000,
        "K": 1024,
        "KIB": 1024,
        "MB": 1000**2,
        "M": 1024**2,
        "MIB": 1024**2,
        "GB": 1000**3,
        "G": 1024**3,
        "GIB": 1024**3,
        "TB": 1000**4,
        "T": 1024**4,
        "TIB": 1024**4,
    }
    return int(value * multipliers.get(unit, 0))


def _docker_pullable_image_ids(image_ids: list[str], timeout: int) -> set[str]:
    """Return the IDs that have a registry digest, so they can be pulled again.

    Images that vanish during the call make ``inspect`` fail, but the other
    lines stay valid. An image without a line is treated as not pullable.
    """
    _, out = docker_call(
        ["image", "inspect", "--format", "{{.Id}}\t{{len .RepoDigests}}", *image_ids],
        timeout,
    )
    pullable: set[str] = set()
    for line in out.splitlines():
        image_id, _, digests = line.strip().partition("\t")
        if digests.isdigit() and int(digests) > 0:
            pullable.add(image_id)
    return pullable


def docker_remove_unused_old_images(
    min_days: float = DEFAULT_DOCKER_IMAGE_MIN_DAYS,
    timeout: int = DOCKER_CALL_TIMEOUT_SECONDS,
    *,
    dry_run: bool = False,
) -> TierResult:
    """Remove old images that no container references and a registry can provide.

    Images that exist only on this computer are kept and counted. Removal never
    uses force, so the daemon still refuses an image that came into use.
    """
    tier = "docker-unused-images"
    used = _docker_used_image_refs(timeout)
    if used is None:
        return TierResult(tier, attempted=False, skipped_reason="docker unavailable")
    ok, out = docker_call(
        [
            "images",
            "--no-trunc",
            "--format",
            "{{.ID}}\t{{.Repository}}:{{.Tag}}\t{{.CreatedAt}}\t{{.Size}}",
        ],
        timeout,
    )
    if not ok:
        return TierResult(tier, attempted=False, skipped_reason=out)
    cutoff = time.time() - min_days * 86400.0
    # One image can have several names. Decide once for all of them.
    names: dict[str, list[str]] = {}
    created: dict[str, float] = {}
    sizes: dict[str, int] = {}
    for line in out.splitlines():
        parts = [p.strip() for p in line.split("\t")]
        if len(parts) < 3:
            continue
        image_id, name, created_at = parts[:3]
        size_bytes = _parse_docker_size_bytes(parts[3]) if len(parts) >= 4 else 0
        names.setdefault(image_id, []).append(name)
        created[image_id] = _parse_docker_created(created_at)
        sizes[image_id] = max(sizes.get(image_id, 0), size_bytes)
    unreadable = 0
    younger_unused = 0
    younger_bytes = 0
    old: list[str] = []
    for image_id, image_names in names.items():
        if any("<none>" in name for name in image_names) or _docker_image_is_used(
            image_id, image_names, *used
        ):
            continue
        if created[image_id] == 0.0:
            unreadable += 1
        elif created[image_id] <= cutoff:
            old.append(image_id)
        else:
            younger_unused += 1
            younger_bytes += sizes.get(image_id, 0)
    pullable = _docker_pullable_image_ids(old, timeout) if old else set()
    if dry_run:
        estimated = sum(sizes.get(image_id, 0) for image_id in old if image_id in pullable)
        return TierResult(
            tier,
            note=(
                f"szacunkowo ~{estimated / 1024**3:.2f} GB starych nieużywanych obrazów "
                f"({sum(1 for image_id in old if image_id in pullable)} szt.)"
            ),
            estimated_bytes=estimated,
        )
    removed = refused = 0
    local_only_bytes = 0
    last_error = ""
    for image_id in old:
        if image_id not in pullable:
            local_only_bytes += sizes.get(image_id, 0)
            continue
        ok, out = docker_call(["rmi", *names[image_id]], timeout)
        if ok:
            removed += 1
            continue
        refused += 1
        last_error = (out or "docker rmi failed").strip()[:240]
        if "timed out" in out:
            break  # A busy daemon would make every further image wait as long.
    local_only = len(old) - len(pullable)
    parts_note = [
        f"{text}: {n}"
        for n, text in (
            (removed, "usunięto obrazów"),
            (local_only, "zachowano obrazów istniejących tylko lokalnie"),
            (unreadable, "pominięto obrazów z nieczytelną datą"),
            (refused, "nie udało się usunąć obrazów"),
        )
        if n
    ]
    if local_only and local_only_bytes > 0:
        parts_note = [
            f"{p} (~{local_only_bytes / 1024**3:.1f} GB)"
            if p.startswith("zachowano obrazów istniejących tylko lokalnie:")
            else p
            for p in parts_note
        ]
    if younger_unused and younger_bytes > 0:
        parts_note.append(
            f"pominięto młodszych nieużywanych obrazów: {younger_unused} (~{younger_bytes / 1024**3:.1f} GB)"
        )
    if refused and last_error:
        parts_note.append(f"ostatni błąd rmi: {last_error}")
    if (younger_bytes + local_only_bytes) >= 1024**3:
        parts_note.append("sprawdź: docker system df")
    return TierResult(tier, note=", ".join(parts_note))


def docker_buildcache_tier(
    timeout: float = DOCKER_CALL_TIMEOUT_SECONDS, *, dry_run: bool = False
) -> TierResult:
    """Prune every buildx builder cache within ``timeout`` seconds, or only estimate it.

    Dangling images belong to :func:`docker_prune_dangling`; counting them here
    too would report the same bytes twice.
    """
    from fixos.cli import _cleanup_space as space

    tier = "docker-buildcache"
    deadline = time.monotonic() + timeout
    scan = space._docker_buildcache_scan()
    if scan.get("error"):
        return TierResult(tier, attempted=False, skipped_reason=str(scan["error"])[:200])
    builders = [t for t in scan.get("targets") or [] if t.get("kind") == "builder"]
    if not builders:
        return TierResult(tier)
    if dry_run:
        known = [t["reclaimable_bytes"] for t in builders if t.get("reclaimable_bytes") is not None]
        estimated = sum(known)
        return TierResult(
            tier,
            note=(
                f"szacunkowo ~{estimated / 1000**3:.2f} GB cache buildx "
                f"(rozmiar znany dla {len(known)} z {len(builders)} builderów)"
            ),
            estimated_bytes=estimated,
        )
    pruned = 0
    errors: list[str] = []
    for target in builders:
        name = str(target["name"])
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            errors.append(f"{name}: pominięto, skończył się czas")
            continue
        ok, out = docker_call(list(target["command"])[1:], max(1, int(remaining)))
        if ok:
            pruned += 1
        elif "No such container" in out and "buildx_buildkit" in out:
            errors.append(
                f"{name}: brak kontenera buildx (No such container) — sprawdź "
                f"'docker buildx ls' i usuń wpis: docker buildx rm {name}"
            )
        else:
            errors.append(f"{name}: {(out or 'docker buildx prune failed').strip()[:220]}")
    message = "; ".join(errors)[:600]
    if not pruned:
        return TierResult(tier, attempted=False, skipped_reason=message)
    note = f"wyczyszczono cache builderów: {pruned}"
    return TierResult(tier, note=f"{note}; błędy: {message}" if message else note)


def run_free_target_ladder(
    goal_gb: float | None = None,
    *,
    tiers: list[Callable[[], TierResult]],
    free_fn: Callable[[], int] = lambda: free_bytes("/"),
    echo: Callable[[str], None] = print,
    dry_run: bool = False,
) -> LadderReport:
    """Run tiers in order, stopping once free space reaches ``goal_gb``.

    When ``goal_gb`` is ``None``, defaults to :func:`default_free_target_gb`
    aligned with the hostguard 5% storage floor. Tiers are callables returning
    :class:`TierResult`. Measure the observed change around an executing tier.
    Simulated or skipped tiers cannot reclaim space, though the host's
    available capacity can still change.
    """
    if goal_gb is None:
        goal_gb = default_free_target_gb("/")
    report = LadderReport(
        goal_bytes=int(goal_gb * 1024**3),
        started_free_bytes=free_fn(),
    )
    report.ended_free_bytes = report.started_free_bytes
    if report.started_free_bytes >= report.goal_bytes:
        echo(
            f"Cel już osiągnięty: {report.started_free_bytes / 1024**3:.1f} GB wolnego "
            f"(cel {goal_gb:.1f} GB)."
        )
        return report
    for tier in tiers:
        before = free_fn()
        result = tier()
        after = free_fn()
        result.bytes_freed = max(0, after - before) if result.attempted and not dry_run else 0
        report.tiers.append(result)
        report.ended_free_bytes = after
        if result.attempted:
            detail = result.skipped_reason or result.note
            outcome = "symulacja" if dry_run else f"zwolniono {result.bytes_freed / 1024**3:.2f} GB"
            echo(
                f"  • {result.name}: {outcome}"
                + (f" ({detail})" if detail else "")
            )
        else:
            echo(f"  • {result.name}: pominięto ({result.skipped_reason})")
        if dry_run:
            continue
        if after >= report.goal_bytes:
            break
    return report


def sudo_noninteractive_available(timeout: float = 5.0) -> bool:
    """Return True when passwordless `sudo -n true` succeeds on this host."""
    try:
        proc = subprocess.run(
            ["sudo", "-n", "true"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def journal_vacuum_tier(
    size: str = "500M",
    *,
    dry_run: bool = False,
    interactive: bool = False,
) -> TierResult:
    """Vacuum systemd journal to ``size`` as a privileged free-target tier."""
    from fixos.cli._cleanup_space import (
        _journal_usage_bytes,
        _run_cmd,
        _size_bytes,
    )

    try:
        usage = _run_cmd(["journalctl", "--disk-usage"])
    except (OSError, subprocess.TimeoutExpired) as exc:
        return TierResult("journal-vacuum", attempted=False, skipped_reason=str(exc)[:200])
    if usage.returncode != 0:
        return TierResult(
            "journal-vacuum",
            attempted=False,
            skipped_reason="journalctl niedostępny",
        )
    current = _journal_usage_bytes(usage.stdout or "")
    target = _size_bytes(size)
    if current is not None and target is not None and current <= target:
        return TierResult("journal-vacuum", attempted=True, note=f"już <= {size}")
    cmd = [*([ "sudo" ] if interactive else ["sudo", "-n"]), "journalctl", f"--vacuum-size={size}"]
    if dry_run:
        return TierResult("journal-vacuum", attempted=True, note=f"symulacja: {' '.join(cmd)}")
    try:
        res = _run_cmd(cmd, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return TierResult("journal-vacuum", attempted=False, skipped_reason=str(exc)[:200])
    if res.returncode != 0:
        detail = (res.stderr or res.stdout or "sudo/journalctl error").strip()[:200]
        return TierResult("journal-vacuum", attempted=False, skipped_reason=detail)
    return TierResult("journal-vacuum", attempted=True)


def snap_old_tier(
    *,
    dry_run: bool = False,
    interactive: bool = False,
    retain: int = 2,
) -> TierResult:
    """Cap `refresh.retain` and remove disabled snap revisions cleanly."""
    from fixos.cli._cleanup_space import (
        _ensure_snap_refresh_retain,
        _run_cmd,
        _snap_disabled_revisions,
        _with_sudo_mode,
    )

    retain_ok, retain_detail = _ensure_snap_refresh_retain(
        target=retain, dry_run=dry_run, yes=not interactive
    )
    candidates = _snap_disabled_revisions()
    if candidates is None and not retain_ok:
        return TierResult(
            "snap-old",
            attempted=False,
            skipped_reason=retain_detail or "snap niedostępny",
        )
    if not candidates:
        note = retain_detail if retain_ok else "brak wyłączonych rewizji"
        return TierResult("snap-old", attempted=True, note=note)
    if dry_run:
        return TierResult(
            "snap-old",
            attempted=True,
            note=f"symulacja: {len(candidates)} wyłączonych rewizji",
        )
    failures: list[str] = []
    for item in candidates:
        cmd = _with_sudo_mode(item["command"], noninteractive=not interactive)
        try:
            res = _run_cmd(cmd, timeout=300)
            if res.returncode != 0:
                failures.append((res.stderr or res.stdout or "błąd").strip()[:120])
        except (OSError, subprocess.TimeoutExpired) as exc:
            failures.append(str(exc)[:120])
    if len(failures) == len(candidates):
        return TierResult("snap-old", attempted=False, skipped_reason=failures[0])
    return TierResult("snap-old", attempted=True)


def syslog_rotations_tier(
    *,
    dry_run: bool = False,
    interactive: bool = False,
    log_dir: Path = Path("/var/log"),
) -> TierResult:
    """Remove rotated `/var/log/syslog.<N>*` files when space goal is unmet."""
    from fixos.cli._cleanup_space import _run_cmd, _syslog_rotation_candidates

    candidates = _syslog_rotation_candidates(log_dir=log_dir)
    if not candidates:
        return TierResult("syslog-rotations", attempted=True, note="brak starych rotacji")
    sudo = ["sudo"] if interactive else ["sudo", "-n"]
    paths = [str(item["path"]) for item in candidates]
    if dry_run:
        return TierResult(
            "syslog-rotations",
            attempted=True,
            note=f"symulacja: {len(paths)} plików",
        )
    try:
        res = _run_cmd([*sudo, "rm", "-f", "--", *paths], timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return TierResult("syslog-rotations", attempted=False, skipped_reason=str(exc)[:200])
    if res.returncode != 0:
        detail = (res.stderr or res.stdout or "sudo/rm error").strip()[:200]
        return TierResult("syslog-rotations", attempted=False, skipped_reason=detail)
    return TierResult("syslog-rotations", attempted=True)


def print_privileged_hints(
    goal_gb: float,
    report: LadderReport,
    attempted_privileged: Iterable[str] = (),
) -> None:
    """Print exact next steps needing privileges when the goal is unmet."""
    if report.goal_reached:
        return
    attempted_set = set(attempted_privileged)
    hints: list[tuple[str, list[str]]] = [
        (
            "snap-old",
            [
                "  sudo snap set system refresh.retain=2   # ogranicz przyszłe rewizje",
                "  snap list --all | awk '/disabled/{print $1, $3}' | "
                'while read n r; do sudo snap remove "$n" --revision="$r"; done',
            ],
        ),
        (
            "journal-vacuum",
            ["  sudo journalctl --vacuum-size=500M      # przycięcie dziennika"],
        ),
        (
            "syslog-rotations",
            ["  sudo rm /var/log/syslog.[0-9].gz        # stare rotacje sysloga"],
        ),
    ]
    remaining = [line for tier_name, lines in hints if tier_name not in attempted_set for line in lines]
    gap_gb = (report.goal_bytes - report.ended_free_bytes) / 1024**3
    print()
    if not remaining:
        print(
            f"Brakuje ~{gap_gb:.1f} GB do celu {goal_gb:.1f} GB; "
            "pule uprzywilejowane (journal, snap, syslog) zostały już sprawdzone."
        )
        return
    print(
        f"Brakuje ~{gap_gb:.1f} GB do celu {goal_gb:.1f} GB. "
        "Kolejne pule wymagają uprawnień — wykonaj ręcznie lub użyj `--privileged`:"
    )
    for line in remaining:
        print(line)
