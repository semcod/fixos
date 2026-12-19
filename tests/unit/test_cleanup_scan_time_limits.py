"""Time limits of the scans in ``fixos cleanup --free-gb`` (#312)."""

from __future__ import annotations

import threading
import time

from fixos.cli._cleanup_space import _cleanup_state_old
from fixos.diagnostics import native_scan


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
