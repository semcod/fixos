"""Tests for the read-only memory steps."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from fixos.diagnostics import memory_pressure as memory

_GB = 1024**3


def _snapshot(ram=50.0, swap=10.0):
    return {
        "ram_total_bytes": 32 * _GB, "ram_available_bytes": 16 * _GB, "ram_used_bytes": 16 * _GB,
        "ram_percent": ram, "swap_total_bytes": 8 * _GB, "swap_used_bytes": 0, "swap_percent": swap,
    }


@pytest.mark.parametrize(
    ("ram", "swap", "stalled", "level"),
    [
        (50, 10, 0, "ok"), (50, 10, None, "ok"), (50, 99, 0, "warning"),
        (85, 10, 0, "warning"), (50, 10, 2, "warning"), (95, 10, 0, "critical"), (50, 10, 12, "critical"),
    ],
)
def test_level(monkeypatch, ram, swap, stalled, level):
    monkeypatch.setattr(memory, "capture_memory_snapshot", lambda: _snapshot(ram, swap))
    monkeypatch.setattr("fixos.diagnostics.quick_snapshot._read_pressure_avg10", lambda *_: stalled)
    assert memory.observe({}, {})["level"] == level


def test_files_in_memory_lead_to_the_storage_flow(monkeypatch):
    class Cleaner:
        def scan_memory(self):
            return {"candidates": [{"name": "evince", "total_memory_bytes": _GB}]}

    monkeypatch.setattr(memory, "IdleMemoryCandidateCleaner", Cleaner)
    observed = {
        **_snapshot(), "level": "ok", "files_in_memory_bytes": 9 * _GB,
        "files_in_memory": [{"path": "/tmp", "bytes": 9 * _GB}],
    }
    advice = memory.advise({}, {"fixos://memory/observe": observed})["advice"]
    assert [item["cause"] for item in advice] == ["files-in-memory", "idle-applications"]
    assert advice[0]["command"] == "fixos flow run storage --set path=/tmp"

    observed["files_in_memory_bytes"] = _GB
    assert memory.advise({}, {"fixos://memory/observe": observed})["count"] == 1


def test_programs_are_grouped_and_limited(monkeypatch):
    def process(pid, name, rss):
        info = {"name": name, "memory_info": rss and SimpleNamespace(rss=rss)}
        return SimpleNamespace(pid=pid, info=info)

    processes = [
        process(1, "small", 5), process(2, "web", 40), process(3, "web", 30),
        process(4, "swapped", 10), process(5, "hidden", None),
    ]
    monkeypatch.setattr(memory.psutil, "process_iter", lambda _fields: processes)
    monkeypatch.setattr(memory, "read_process_vmswap_bytes", lambda pid: 90 if pid == 4 else 0)

    result = memory.consumers({"limit": 2}, {})
    assert result["count"] == 3
    assert [(p["name"], p["processes"], p["ram_bytes"], p["swap_bytes"]) for p in result["programs"]] == [
        ("swapped", 1, 10, 90), ("web", 2, 70, 0),
    ]
