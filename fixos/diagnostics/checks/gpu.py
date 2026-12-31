"""Optional GPU statistics from fixgpu (https://pypi.org/project/fixgpu/).

fixgpu is not a dependency. Without it the hardware report stays as it was.
"""

from typing import Any, Optional

try:
    from fixgpu.api import observation as _observation
except ImportError:  # optional package
    _observation = None

_MIB = 1024 * 1024
_NVIDIA = "nvidia-smi"


def _one_row_per_card(devices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop the DRM row of a card that nvidia-smi already describes."""
    covered = {
        row.get("pci_address") for row in devices if row.get("source") == _NVIDIA
    } - {None}
    return [
        row
        for row in devices
        if row.get("source") == _NVIDIA or row.get("pci_address") not in covered
    ]


def _describe(row: dict[str, Any]) -> str:
    name = row.get("model") or f"{row.get('vendor')}:{row.get('device')}"
    parts = [f"{row.get('pci_address') or row.get('local_id')} {name}"]
    if row.get("driver"):
        parts.append(f"driver {row['driver']}")
    used, total = row.get("vram_used_bytes"), row.get("vram_total_bytes")
    if used is not None and total is not None:
        parts.append(f"VRAM {used // _MIB}/{total // _MIB} MiB")
    for key, label, unit in (
        ("busy_percent", "load", "%"),
        ("temperature_c", "temperature", " °C"),
        ("power_w", "power", " W"),
    ):
        if row.get(key) is not None:
            parts.append(f"{label} {row[key]:g}{unit}")
    return ", ".join(parts)


def gpu_stats() -> Optional[str]:
    """Return one line per card, or None without fixgpu or a visible card."""
    if _observation is None:
        return None
    try:
        rows = _one_row_per_card(_observation()["devices"])
        return "\n".join(_describe(row) for row in rows) or None
    except Exception:  # an optional extra must not break the diagnostics
        return None
