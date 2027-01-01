"""Find and repair local swap services that create a systemd boot cycle.

A service ordered before ``swap.target`` must not use the default dependencies:
they order it after ``sysinit.target``, which itself waits for swap. systemd
breaks such a cycle by dropping jobs, for example the early ``/tmp`` mount. The
directories prepared in ``/tmp`` are then hidden, a user process recreates
``/tmp/.X11-unix`` and the login screen fails.
"""

from __future__ import annotations

import os
import stat
import subprocess
import tempfile
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

UNIT_DIR = Path("/etc/systemd/system")
BACKUP_DIR = Path("/var/backups/fixos")
LATE_TARGETS = frozenset({"local-fs.target", "sysinit.target", "basic.target"})
FALSE_VALUES = frozenset({"no", "false", "off", "0", "n", "f"})
MAX_UNIT_BYTES = 256 * 1024
SIMULATIONS = 3  # systemd breaks cycles in a varying order

REASONS = {
    "boot_cycle": "Usługa swapu tworzy cykl startu i może opóźnić montowanie /tmp.",
    "admin_required": "Zapis wymaga administratora. Użyj instalacji systemowej przez sudo.",
    "verified": "Poprawka zapisana i potwierdzona. Zadziała od następnego rozruchu.",
    "no_cycle": "Żadna lokalna usługa swapu nie tworzy cyklu startu.",
    "no_systemd": "Brak lokalnych usług systemd.",
    "drop_in": "Usługa ma dodatkowe pliki .d. Sprawdź ją ręcznie.",
    "line_continuation": "Plik usługi ma łamane wiersze. Sprawdź go ręcznie.",
    "untrusted_file": "Właściciel, prawa lub typ pliku usługi są nietypowe.",
    "simulation_failed": "Symulacja startu nie potwierdziła poprawki. Nic nie zmieniono.",
    "simulation_unavailable": "Nie można uruchomić systemd-analyze. Nic nie zmieniono.",
    "changed_meanwhile": "Plik usługi zmienił się podczas kontroli. Ponów polecenie.",
    "write_failed": "Nie udało się zapisać poprawki.",
    "reload_failed": "Plik poprawiono, ale systemctl daemon-reload nie powiodło się.",
}

Runner = Callable[..., "subprocess.CompletedProcess[str]"]


class Refusal(Exception):
    """A stable reason code from ``REASONS``."""


def _unit_settings(text: str) -> dict[str, list[str]]:
    """Return the [Unit] settings; an empty value resets a list, as in systemd."""
    settings: dict[str, list[str]] = {}
    section = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line[0] in "#;":
            continue
        if line.startswith("["):
            section = line
        elif section == "[Unit]":
            if line.endswith("\\"):
                raise Refusal("line_continuation")
            key, _, value = line.partition("=")
            values = value.split()
            settings[key.strip()] = (
                settings.get(key.strip(), []) + values if values else []
            )
    return settings


def creates_cycle(text: str) -> bool:
    """Tell whether an enabled unit with this text closes a cycle around swap."""
    unit = _unit_settings(text)
    if "swap.target" not in unit.get("Before", []):
        return False
    default_deps = unit.get("DefaultDependencies", ["yes"])[-1:]
    uses_defaults = not default_deps or default_deps[0].lower() not in FALSE_VALUES
    return uses_defaults or bool(LATE_TARGETS.intersection(unit.get("After", [])))


def repaired_text(text: str) -> str:
    """Return the unit without late ordering. Other sections stay unchanged."""
    _unit_settings(text)  # refuses what cannot be edited line by line
    output: list[str] = []
    section, added = "", False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            section = stripped
            output.append(line)
            if section == "[Unit]" and not added:
                added = True
                output += [
                    "# fixos: swap starts before local-fs.target and sysinit.target",
                    "DefaultDependencies=no",
                    "Conflicts=shutdown.target",
                    "Before=shutdown.target",
                ]
            continue
        key, separator, value = stripped.partition("=")
        if section == "[Unit]" and separator and key.strip() == "DefaultDependencies":
            continue
        if section == "[Unit]" and separator and key.strip() == "After" and value.strip():
            kept = [name for name in value.split() if name not in LATE_TARGETS]
            if kept:
                output.append("After=" + " ".join(kept))
            continue
        output.append(line)
    return "\n".join(output) + "\n"


def _enabled(unit_dir: Path, name: str) -> bool:
    return any(
        os.path.lexists(folder / name)
        for pattern in ("*.wants", "*.requires")
        for folder in unit_dir.glob(pattern)
    )


def _read(path: Path, owner: int) -> str:
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid != owner
        or (os.name == "posix" and info.st_mode & 0o022)
        or info.st_size > MAX_UNIT_BYTES
    ):
        raise Refusal("untrusted_file")
    return path.read_bytes().decode("utf-8")


def _simulated_cycles(name: str, text: str, run: Runner) -> int:
    """Count boot cycles that contain the unit, without touching the system."""
    with tempfile.TemporaryDirectory(prefix="fixos-boot-") as staging:
        (Path(staging) / name).write_bytes(text.encode("utf-8"))
        # The trailing colon keeps the regular unit directories after this one.
        env = {**os.environ, "SYSTEMD_UNIT_PATH": f"{staging}:", "LC_ALL": "C"}
        try:
            result = run(
                ["systemd-analyze", "verify", "default.target"],
                capture_output=True, text=True, timeout=60, check=False, env=env,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise Refusal("simulation_unavailable") from error
    return sum(
        name in line and ("Found ordering cycle on" in line or "Found dependency on" in line)
        for line in result.stderr.splitlines()
    )


def _replace(path: Path, text: str, backup_dir: Path) -> Path:
    """Keep a copy of the old file, then swap in the new one atomically."""
    backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = backup_dir / f"{path.name}.{stamp}.bak"
    with backup.open("xb") as stream:
        stream.write(path.read_bytes())
        stream.flush()
        os.fsync(stream.fileno())
    descriptor, temporary = tempfile.mkstemp(prefix=".fixos-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(text.encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, stat.S_IMODE(path.stat().st_mode))
        os.replace(temporary, path)
    except OSError:
        Path(temporary).unlink(missing_ok=True)
        raise
    return backup


def _repair(row: dict[str, Any], path: Path, old: str, new: str, owner: int,
            backup_dir: Path, run: Runner) -> None:
    if _read(path, owner) != old:
        raise Refusal("changed_meanwhile")
    try:
        row["backup"] = str(_replace(path, new, backup_dir))
    except OSError as error:
        raise Refusal("write_failed") from error
    row["completed"].append("rewrite")
    try:
        reload = run(["systemctl", "daemon-reload"], capture_output=True, text=True,
                     timeout=60, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        raise Refusal("reload_failed") from error
    if reload.returncode != 0:
        raise Refusal("reload_failed")
    row["completed"].append("daemon-reload")
    if creates_cycle(_read(path, owner)):
        raise Refusal("write_failed")


def _inspect(path: Path, apply: bool, is_root: bool, owner: int,
             backup_dir: Path, run: Runner) -> dict[str, Any] | None:
    row: dict[str, Any] = {"id": "boot", "path": str(path), "status": "planned",
                           "reason": "boot_cycle", "plan": [], "completed": []}
    try:
        old = _read(path, owner)
        if not creates_cycle(old):
            return None
        if path.with_name(path.name + ".d").exists():
            raise Refusal("drop_in")
        new = repaired_text(old)
        row["cycles_before"] = _simulated_cycles(path.name, old, run)
        after = [_simulated_cycles(path.name, new, run) for _ in range(SIMULATIONS)]
        row["cycles_after"] = max(after)
        if row["cycles_after"] or creates_cycle(new):
            raise Refusal("simulation_failed")
        row["plan"] = ["rewrite", "daemon-reload"]
        if not apply:
            return row
        if not is_root:
            return {**row, "status": "needs_root", "reason": "admin_required"}
        _repair(row, path, old, new, owner, backup_dir, run)
        return {**row, "status": "repaired", "reason": "verified"}
    except Refusal as error:
        status = "partial" if row["completed"] else "blocked"
        return {**row, "status": status, "reason": str(error)}
    except (OSError, UnicodeDecodeError):
        status = "partial" if row["completed"] else "blocked"
        return {**row, "status": status, "reason": "untrusted_file"}


def check_boot_order(
    *,
    apply: bool = False,
    unit_dir: Path = UNIT_DIR,
    backup_dir: Path = BACKUP_DIR,
    owner: int = 0,
    is_root: bool | None = None,
    run: Runner = subprocess.run,
) -> list[dict[str, Any]]:
    """Inspect enabled local services; write only when ``apply`` is true."""
    if is_root is None:
        is_root = getattr(os, "geteuid", lambda: -1)() == 0
    skipped = {"id": "boot", "path": str(unit_dir), "plan": [], "completed": []}
    if not unit_dir.is_dir():
        return [{**skipped, "status": "skipped", "reason": "no_systemd"}]
    rows = []
    for path in sorted(unit_dir.glob("*.service")):
        # Links point to vendor units or masks; those are not local services.
        if path.is_symlink() or not _enabled(unit_dir, path.name):
            continue
        try:
            if b"swap.target" not in path.read_bytes():
                continue
        except OSError:
            continue
        row = _inspect(path, apply, is_root, owner, backup_dir, run)
        if row is not None:
            rows.append(row)
    return rows or [{**skipped, "status": "ok", "reason": "no_cycle"}]
