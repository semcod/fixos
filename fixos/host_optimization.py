"""Schedule explicitly enrolled maintenance without interrupting running work."""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import time
from html import escape
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import NamedTemporaryFile

SCHEMA = "wellmanifest.fixos/host-optimization/v1"
LIMITS = {"cpuSome": 25.0, "ioFull": 5.0, "memoryFull": 2.0}
BUS_HOST = "127.0.0.1"


def observe() -> dict:
    try:
        from hostguard.optimization import observe as hostguard_observe
    except ImportError:
        return {
            "observedAt": time.time(),
            "swapPercent": None,
            "error": "HOSTGUARD_MAINTENANCE_PROBE_UNAVAILABLE",
            **{metric: {"avg10": None, "avg60": None} for metric in LIMITS},
        }
    return hostguard_observe()


def decision(evidence: dict, previous: dict, *, max_delay: int, now: float) -> dict:
    reason = [
        metric for metric, threshold in LIMITS.items()
        if all(evidence[metric][window] is not None and evidence[metric][window] >= threshold
               for window in ("avg10", "avg60"))
    ]
    first = previous.get("deferredSince")
    if type(first) not in (int, float) or not 0 <= now - first:
        first = now
    incomplete = any(value is None for metric in LIMITS for value in evidence[metric].values())
    if reason:
        status = "defer" if now - first < max_delay else "allow-deadline"
    else:
        status = "allow-unknown" if incomplete else "allow"
    return {
        "status": status,
        "signals": reason,
        "deferredSince": first if status == "defer" else None,
        "observedAt": evidence["observedAt"],
        "maxDelaySeconds": max_delay,
    }


def _read_state(path: Path) -> dict:
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_state(path: Path, value: dict) -> None:
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(value, stream, allow_nan=False)
            stream.flush()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def gate(unit: str, root: Path, max_delay: int) -> dict:
    """systemd ExecCondition for a periodic oneshot, with a bounded deferral."""
    import fcntl

    path = root / (unit + ".json")
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        evidence = observe()
        result = decision(evidence, _read_state(path), max_delay=max_delay, now=evidence["observedAt"])
        _write_state(path, result)
    return result


def _oqllm_advisory(port: int) -> dict:
    # Fixed local targets keep the periodic read bounded independently of bus traffic.
    try:
        from oqllm.uribus import assess, candidate_targets, fetch_json
    except ImportError:
        return {"verdict": "unknown", "lane": "wait_for_bus", "authority": "advisory_only",
                "reasons": ["OQLLM_ASSESSMENT_UNAVAILABLE"]}
    url = f"http://{BUS_HOST}:{port}"
    breakers = {}
    errors = []
    for target in candidate_targets([]):
        payload, error = fetch_json(url, f"/v1/evaluation/circuit-breaker?target_urn={target}",
                                    timeout_seconds=0.6)
        if payload and payload.get("sample_size"):
            breakers[target] = payload
        if error:
            errors.append(error)
    result = assess({"url": url, "available": bool(breakers), "circuitBreakers": breakers,
                     "errors": errors or ["NO_HOST_EVIDENCE"]})
    if errors and result["verdict"] == "allow":
        result.update(verdict="unknown", lane="wait_for_bus", reasons=errors)
    return {key: result[key] for key in ("verdict", "lane", "authority", "reasons")}


def _publish(port: int, planned: dict) -> bool:
    # Record that the classification ran successfully, including a defer result.
    # This producer is separate from the FixOS host breaker.
    host = re.sub(r"[^a-z0-9._-]+", "-", socket.gethostname().lower()).strip("-") or "local"
    status = planned["status"]
    signals = planned["signals"]
    fingerprint = "-".join((status, *signals))
    uid = f"fixos-maintenance-{host}-{int(planned['observedAt']) // 300}-{fingerprint}"
    request = {
        "uri": "proc://uribus/eval/record", "tenant": "default", "idempotency_key": uid,
        "arguments": {
            "subject_event_id": uid, "target_urn": f"urn:fixos:maintenance:{host}",
            "outcome": "succeeded", "executor": "service:fixos", "duration_ms": 0.0,
            "progress_delta": 0, "state_clean": True,
            "reason_code": "FIXOS_MAINTENANCE_" + status.upper().replace("-", "_"),
            "detail": "signals=" + (",".join(signals) or "none"),
        },
    }
    connection = HTTPConnection(BUS_HOST, port, timeout=1.0)
    try:
        connection.request("POST", "/v1/uribus/call", json.dumps(request), {
            "Content-Type": "application/json", "X-Urtlog-Principal": "service:fixos",
            "X-Urtlog-Roles": "node,ops", "X-Urtlog-Clearance": "internal",
        })
        response = connection.getresponse()
        payload = json.loads(response.read(65536))
        return 200 <= response.status < 300 and isinstance(payload, dict) and payload.get("ok") is True
    except (OSError, ValueError, HTTPException):
        return False
    finally:
        connection.close()


def refresh(root: Path, unit: str, max_delay: int, bus_port: int) -> dict:
    evidence = observe()
    planned = decision(evidence, _read_state(root / (unit + ".json")),
                       max_delay=max_delay, now=evidence["observedAt"])
    result = {"observedAt": evidence["observedAt"], "oqllm": _oqllm_advisory(bus_port),
              "published": _publish(bus_port, planned)}
    _write_state(root / "uribus.json", result)
    return result


def plan(root: Path, unit: str, max_delay: int) -> dict:
    evidence = observe()
    last = _read_state(root / (unit + ".json"))
    bus = _read_state(root / "uribus.json")
    stamp = bus.get("observedAt")
    if type(stamp) not in (float, int) or not 0 <= evidence["observedAt"] - stamp <= 600:
        bus = {"oqllm": {"verdict": "unknown", "lane": "wait_for_bus", "authority": "advisory_only",
                         "reasons": ["NO_RECENT_URI_BUS_SAMPLE"]}, "published": None}
    return {
        "schema": SCHEMA, "unit": unit, "evidence": evidence, "lastGate": last or None,
        "plan": decision(evidence, last, max_delay=max_delay, now=evidence["observedAt"]),
        "uriBus": bus,
    }


def tutorial(port: int) -> dict:
    return {
        "schema": "cotutorial.tutorial/v1", "id": "fixos-host-pressure",
        "title": "Sprawdź ochronę aktywnych projektów",
        "summary": "Odczytaj HostGuard, decyzję FixOS i opinię OQLLM z UriBus.",
        "steps": [{
            "id": "check-optimization", "title": "Sprawdź plan i ostatnią decyzję",
            "actor": "machine", "kind": "read",
            "description": "Odczytaj pomiary PSI, stan kolejki i tryb OQLLM.",
            "probe": {"type": "http_json", "url": f"http://127.0.0.1:{port}/api/optimization",
                      "required_keys": ["evidence", "plan", "lastGate", "uriBus"]},
        }],
    }


def _page(report: dict) -> str:
    evidence = report["evidence"]
    status_labels = {"allow": "Start dozwolony", "defer": "Start przełożony",
                     "allow-deadline": "Start po osiągnięciu limitu odroczenia",
                     "allow-unknown": "Start dozwolony przy niepełnym pomiarze"}
    advisory_labels = {"allow": "normalny tryb", "caution": "tylko walidacja",
                       "defer": "odrocz nowe wywołania", "unknown": "brak danych"}
    planned = report["plan"]
    oqllm = report["uriBus"]["oqllm"]
    data = (
        ("Zadanie w tle", report["unit"]),
        ("Plan dla kolejnego startu", status_labels[planned["status"]]),
        ("Ostatnia decyzja bramki", status_labels.get((report["lastGate"] or {}).get("status"),
                                                       "oczekuje na timer")),
        ("CPU PSI some, 10 s / 60 s", f"{evidence['cpuSome']['avg10']} / {evidence['cpuSome']['avg60']}%"),
        ("Dysk PSI full, 10 s / 60 s", f"{evidence['ioFull']['avg10']} / {evidence['ioFull']['avg60']}%"),
        ("Pamięć PSI full, 10 s / 60 s", f"{evidence['memoryFull']['avg10']} / {evidence['memoryFull']['avg60']}%"),
        ("Swap", f"{evidence['swapPercent']}%"),
        ("Opinia OQLLM z UriBus", advisory_labels.get(oqllm["verdict"], "brak danych")),
    )
    rows = "".join(f"<dt>{escape(label)}</dt><dd>{escape(value)}</dd>" for label, value in data)
    return (
        '<!doctype html><html lang="pl"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        '<title>Optymalizacja hosta · FixOS</title><style>'
        'body{font:1rem system-ui;max-width:48rem;margin:3rem auto;padding:0 1rem;color:#17242b;background:#f3f6f7}'
        'dd{margin:0;padding:0 0 .85rem;font-weight:600}dt{color:#3f5964}a{color:#126575}</style>'
        '<main><h1>Optymalizacja hosta</h1><p>HostGuard mierzy presję CPU, pamięci i dysku. '
        'FixOS dopasowuje moment startu indeksowania w tle.</p>'
        f'<dl>{rows}</dl>'
        '<p><a href="/api/optimization">Dane JSON</a> · <a href="/tutorial.json">Scenariusz CoTutorial</a></p></main></html>'
    )


def serve(root: Path, unit: str, max_delay: int, port: int) -> None:
    class Handler(BaseHTTPRequestHandler):
        timeout = 2

        def do_GET(self):
            if self.path == "/":
                body = _page(plan(root, unit, max_delay)).encode()
                content_type = "text/html; charset=utf-8"
            elif self.path in {"/api/optimization", "/tutorial.json"}:
                result = tutorial(port) if self.path == "/tutorial.json" else plan(root, unit, max_delay)
                body = json.dumps(result, ensure_ascii=False).encode()
                content_type = "application/json; charset=utf-8"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args):
            pass

    with HTTPServer((BUS_HOST, port), Handler) as server:
        server.serve_forever()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "gate", "refresh", "serve"))
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--unit", required=True, help="Explicitly enrolled, periodically retried oneshot")
    parser.add_argument("--max-delay", type=int, default=1200)
    parser.add_argument("--listen-port", type=int)
    parser.add_argument("--bus-port", type=int)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.@-]*\.service", args.unit) or args.max_delay <= 0:
        parser.error("an explicit systemd service and positive deferral deadline are required")
    if args.mode == "serve":
        if not args.listen_port:
            parser.error("--listen-port is required")
        serve(args.state_dir, args.unit, args.max_delay, args.listen_port)
        return 0
    if args.mode == "gate":
        try:
            result = gate(args.unit, args.state_dir, args.max_delay)
        except (ImportError, OSError):
            result = {"status": "allow-unknown", "error": "STATE_UNAVAILABLE"}
    elif args.mode == "refresh":
        if not args.bus_port:
            parser.error("--bus-port is required")
        result = refresh(args.state_dir, args.unit, args.max_delay, args.bus_port)
    else:
        result = plan(args.state_dir, args.unit, args.max_delay)
    print(json.dumps(result, ensure_ascii=False))
    return int(args.mode == "gate" and result["status"] == "defer")


if __name__ == "__main__":
    raise SystemExit(main())
