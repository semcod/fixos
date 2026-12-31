"""GPU statistics are an optional addition to the hardware report (ticket-263)."""

import pytest

from fixos.diagnostics.checks import gpu, hardware

NVIDIA = {
    "source": "nvidia-smi",
    "local_id": "0",
    "pci_address": "0000:01:00.0",
    "model": "NVIDIA GeForce RTX 4060",
    "driver": "580.159.03",
    "vram_total_bytes": 8188 * 1024 * 1024,
    "vram_used_bytes": 2345 * 1024 * 1024,
    "busy_percent": 10.0,
    "temperature_c": 28.0,
    "power_w": None,
}


def drm(address, **values):
    return {
        "source": "linux-drm",
        "local_id": "card1",
        "pci_address": address,
        "vendor": "0x1002",
        "device": "0x744c",
        "vram_total_bytes": None,
        "vram_used_bytes": None,
        "busy_percent": None,
        "temperature_c": None,
        "power_w": None,
        **values,
    }


def observe(monkeypatch, *devices):
    monkeypatch.setattr(gpu, "_observation", lambda: {"devices": list(devices)})


@pytest.fixture
def commands(monkeypatch):
    monkeypatch.setattr(hardware, "_cmd", lambda command: f"ran: {command}")


def test_report_without_fixgpu_is_unchanged_and_with_it_only_gains_a_field(
    monkeypatch, commands
):
    monkeypatch.setattr(gpu, "_observation", None)
    before = hardware.diagnose_hardware()
    assert "gpu_stats" not in before
    assert before["gpu_info"].startswith("ran: lspci")
    assert before["drm_drivers"].startswith("ran: ls /sys/class/drm/")

    observe(monkeypatch, NVIDIA)
    after = hardware.diagnose_hardware()
    assert after.pop("gpu_stats")
    assert after == before


def test_card_seen_by_both_sources_is_listed_once(monkeypatch):
    observe(monkeypatch, NVIDIA, drm("0000:01:00.0"))
    assert gpu.gpu_stats() == (
        "0000:01:00.0 NVIDIA GeForce RTX 4060, driver 580.159.03, "
        "VRAM 2345/8188 MiB, load 10%, temperature 28 °C"
    )


def test_other_cards_keep_their_drm_row_and_zero_values(monkeypatch):
    amd = drm(
        "0000:03:00.0", vram_total_bytes=1024**3, vram_used_bytes=0, busy_percent=0
    )
    observe(monkeypatch, NVIDIA, amd, drm(None))
    assert gpu.gpu_stats().splitlines()[1:] == [
        "0000:03:00.0 0x1002:0x744c, VRAM 0/1024 MiB, load 0%",
        "card1 0x1002:0x744c",
    ]


def test_no_card_or_a_failing_fixgpu_adds_nothing(monkeypatch):
    observe(monkeypatch)
    assert gpu.gpu_stats() is None

    def broken():
        raise RuntimeError("incompatible version")

    monkeypatch.setattr(gpu, "_observation", broken)
    assert gpu.gpu_stats() is None
