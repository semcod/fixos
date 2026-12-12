import sys

import pytest

from fixos import host_optimization as optimization


def evidence(cpu=(0, 0), io=(0, 0), memory=(0, 0), *, at=1000):
    return {
        "observedAt": at,
        "cpuSome": dict(zip(("avg10", "avg60"), cpu)),
        "ioFull": dict(zip(("avg10", "avg60"), io)),
        "memoryFull": dict(zip(("avg10", "avg60"), memory)),
        "swapPercent": 97,
    }


def test_full_swap_or_single_spike_do_not_hold_work():
    planned = optimization.decision(evidence(cpu=(90, 12)), {}, max_delay=1200, now=1000)
    assert planned["status"] == "allow"
    assert planned["signals"] == []


@pytest.mark.skipif(sys.platform != "linux", reason="systemd gate requires Linux")
def test_sustained_pressure_retries_and_eventually_releases(tmp_path, monkeypatch):
    reading = evidence(io=(9, 6))
    monkeypatch.setattr(optimization, "observe", lambda: reading)
    unit = "background.service"
    first = optimization.gate(unit, tmp_path, 1200)
    assert first["status"] == "defer"
    assert first["signals"] == ["ioFull"]
    assert first["deferredSince"] == 1000
    reading["observedAt"] = 1600
    assert optimization.gate(unit, tmp_path, 1200)["deferredSince"] == 1000
    reading["observedAt"] = 2200
    assert optimization.gate(unit, tmp_path, 1200)["status"] == "allow-deadline"
    reading["observedAt"] = 2800
    assert optimization.gate(unit, tmp_path, 1200)["deferredSince"] == 2800


def test_missing_evidence_and_unavailable_advisory_do_not_hold_work(tmp_path, monkeypatch):
    monkeypatch.setattr(optimization, "observe", lambda: evidence(io=(None, 42)))
    (tmp_path / "uribus.json").write_text('{"observedAt": 3, "oqllm": {"verdict": "defer"}}')
    report = optimization.plan(tmp_path, "background.service", 1200)
    assert report["plan"]["status"] == "allow-unknown"
    assert report["uriBus"]["oqllm"]["verdict"] == "unknown"
    assert report["lastGate"] is None


def test_uribus_idempotency_groups_repeats_and_preserves_a_changed_decision(monkeypatch):
    import json
    from io import BytesIO

    requests = []

    class Response(BytesIO):
        status = 200

    class Connection:
        def __init__(self, host, port, timeout):
            assert host == "127.0.0.1"

        def request(self, method, path, body, headers):
            requests.append(json.loads(body))

        def getresponse(self):
            return Response(b'{"ok": true}')

        def close(self):
            pass

    monkeypatch.setattr(optimization, "HTTPConnection", Connection)
    for status, signals, stamp in (("allow", [], 1000), ("allow", [], 1015), ("defer", ["ioFull"], 1016)):
        assert optimization._publish(18799, {"observedAt": stamp, "signals": signals, "status": status})
    keys = [body["idempotency_key"] for body in requests]
    assert keys[0] == keys[1]
    assert keys[1] != keys[2]
