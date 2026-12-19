"""Time limits of the scans in ``fixos cleanup --free-gb`` (#312)."""

from __future__ import annotations

import threading
import time

from fixos.cli._cleanup_space import _cleanup_state_old
from fixos.diagnostics import native_scan
from fixos.diagnostics.service_scanner import ServiceDataScanner, ServiceType


def test_slow_state_folder_does_not_delay_the_cleanup(tmp_path, monkeypatch, capsys):
    release = threading.Event()
    (tmp_path / "slow").mkdir()

    def slow_measure(path):
        release.wait(20)
        return {"bytes": 0, "mtime_ns": 0}

    monkeypatch.setattr(native_scan, "measure_tree", slow_measure)
    started = time.monotonic()
    try:
        _cleanup_state_old(
            False, True, False, True, days=14, roots=[tmp_path], stale_timeout=0.2
        )
    finally:
        release.set()
    assert time.monotonic() - started < 5
    assert "niepełny" in capsys.readouterr().out


def test_partial_plan_holds_only_the_services_already_checked(monkeypatch):
    release = threading.Event()
    reached_slow = threading.Event()
    scanned: list[ServiceType] = []
    order = [t for t in ServiceType if t not in ServiceDataScanner._SKIP_ENUM_SCAN]
    scanner = ServiceDataScanner(threshold_mb=0)
    sample = scanner._docker_unknown_size_service("/nonexistent-sample")

    def fake_scan_service(service_type):
        scanned.append(service_type)
        if service_type is order[0]:
            return [sample]
        reached_slow.set()
        release.wait(20)
        return []

    monkeypatch.setattr(scanner, "scan_service", fake_scan_service)
    monkeypatch.setattr(scanner._cleaner, "build_safe_age_actions", lambda _=None: [])
    worker = threading.Thread(target=scanner.scan_all_services, daemon=True)
    worker.start()
    assert reached_slow.wait(5)
    plan = scanner.get_partial_cleanup_plan()
    release.set()
    worker.join(5)

    assert [item["path"] for item in plan["services"]] == [sample.path]
    assert scanned == order[:2]


def test_partial_plan_is_empty_before_the_first_service():
    assert ServiceDataScanner(threshold_mb=0).get_partial_cleanup_plan() is None
