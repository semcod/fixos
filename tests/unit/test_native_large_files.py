"""Unit tests for safe fixos-native large-files acceleration and Python fallback."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from unittest.mock import MagicMock

from click.testing import CliRunner

from fixos.cli.storage_cmd import storage
from fixos.diagnostics import large_files
from fixos.diagnostics.large_files import _inventory, analyze_large_files
from fixos.diagnostics.native_scan import (
    PROTOCOL,
    probe_native_capabilities,
    scan_large_files_native,
)
from fixos.diagnostics.storage_rules import decide_file


def _make_file(path: Path, size: int, data: bytes = b"data") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        handle.write(data)
        handle.truncate(size)
    return path


def _capabilities_payload(
    *,
    version: str = "0.2.0",
    commands: list[str] | None = None,
    protocol: str = PROTOCOL,
) -> dict:
    return {
        "protocol": protocol,
        "version": version,
        "commands": commands if commands is not None else ["measure", "large-files"],
    }


def _large_files_payload(
    files: list[dict],
    *,
    version: str = "0.2.0",
    status: str = "complete",
    complete: bool = True,
    budget_exhausted: bool = False,
    errors: int = 0,
    error_samples: list[dict] | None = None,
    hardlink_paths_deduplicated: int = 0,
) -> dict:
    return {
        "protocol": PROTOCOL,
        "version": version,
        "status": status,
        "complete": complete,
        "budget_exhausted": budget_exhausted,
        "entries_scanned": len(files) + 1,
        "large_paths": len(files) + hardlink_paths_deduplicated,
        "unique_large_files": len(files),
        "hardlink_paths_deduplicated": hardlink_paths_deduplicated,
        "symlinks_skipped": 0,
        "mounts_skipped": 0,
        "pseudo_filesystems_skipped": 0,
        "errors": errors,
        "error_samples": error_samples or [],
        "files": files,
    }


def _item_from_path(path: Path, observed_paths: list[str] | None = None) -> dict:
    info = path.lstat()
    return {
        "path": str(path),
        "non_utf8": False,
        "logical_bytes": info.st_size,
        "allocated_bytes": getattr(info, "st_blocks", (info.st_size + 511) // 512) * 512,
        "device": info.st_dev,
        "inode": info.st_ino,
        "nlink": info.st_nlink,
        "uid": info.st_uid,
        "mtime_ns": info.st_mtime_ns,
        "observed_paths": observed_paths or [str(path)],
    }


class TestCapabilityProbeAndValidation:
    def test_probe_capabilities_accepts_valid_payload(self, monkeypatch, tmp_path):
        fake = tmp_path / "fixos-native"
        proc = MagicMock(stdout=json.dumps(_capabilities_payload()))
        monkeypatch.setattr("fixos.diagnostics.native_scan.find_native_binary", lambda: fake)
        monkeypatch.setattr("subprocess.run", lambda *a, **kw: proc)
        caps = probe_native_capabilities()
        assert caps is not None
        assert caps["version"] == "0.2.0"
        assert "large-files" in caps["commands"]

    def test_probe_rejects_legacy_010_and_wrong_protocol(self, monkeypatch, tmp_path):
        fake = tmp_path / "fixos-native"
        monkeypatch.setattr("fixos.diagnostics.native_scan.find_native_binary", lambda: fake)

        def fail_cmd(*_a, **_kw):
            raise subprocess.CalledProcessError(2, [str(fake), "capabilities"], stderr="unknown command")

        monkeypatch.setattr("subprocess.run", fail_cmd)
        assert probe_native_capabilities() is None

        bad_proto = MagicMock(stdout=json.dumps(_capabilities_payload(protocol="other/v0")))
        monkeypatch.setattr("subprocess.run", lambda *a, **kw: bad_proto)
        assert probe_native_capabilities() is None

    def test_scan_large_files_native_fallback_matrix(self, monkeypatch, tmp_path):
        root = tmp_path / "scope"
        root.mkdir()
        target = _make_file(root / "model.bin", 4096)
        fake = tmp_path / "fixos-native"
        monkeypatch.setattr("fixos.diagnostics.native_scan.find_native_binary", lambda: fake)

        # Missing large-files capability
        no_cmd = MagicMock(stdout=json.dumps(_capabilities_payload(commands=["measure"])))
        monkeypatch.setattr("subprocess.run", lambda *a, **kw: no_cmd)
        assert scan_large_files_native([root], min_bytes=0, limit=10, max_entries=100, max_seconds=5) is None

        def run_with_payload(payload_or_exc):
            def _runner(cmd, **_kw):
                if cmd[1] == "capabilities":
                    return MagicMock(stdout=json.dumps(_capabilities_payload()))
                if isinstance(payload_or_exc, Exception):
                    raise payload_or_exc
                return MagicMock(stdout=payload_or_exc)

            monkeypatch.setattr("subprocess.run", _runner)
            return scan_large_files_native([root], min_bytes=0, limit=10, max_entries=100, max_seconds=5)

        # Timeout, malformed JSON, untruthful complete flag, out-of-root, below min_bytes, non_utf8
        assert run_with_payload(subprocess.TimeoutExpired(["fixos-native"], 5)) is None
        assert run_with_payload("not-json{") is None

        untruthful = _large_files_payload([_item_from_path(target)], status="complete", complete=True, errors=1)
        assert run_with_payload(json.dumps(untruthful)) is None

        untruthful_budget = _large_files_payload([], status="complete", complete=True, budget_exhausted=True)
        assert run_with_payload(json.dumps(untruthful_budget)) is None

        outside_item = _item_from_path(target)
        outside_item["path"] = str(tmp_path / "outside.bin")
        assert run_with_payload(json.dumps(_large_files_payload([outside_item]))) is None

        too_small = _item_from_path(target)
        too_small["logical_bytes"] = 0
        assert run_with_payload(json.dumps(_large_files_payload([too_small]))) is None

        non_utf8 = _item_from_path(target)
        non_utf8["non_utf8"] = True
        assert run_with_payload(json.dumps(_large_files_payload([non_utf8]))) is None

        # Disabled via env
        monkeypatch.setenv("FIXOS_NATIVE", "off")
        monkeypatch.setattr("fixos.diagnostics.native_scan.find_native_binary", lambda: None)
        assert scan_large_files_native([root], min_bytes=0, limit=10, max_entries=100, max_seconds=5) is None


class TestAnalyzeLargeFilesIntegration:
    def test_uses_native_backend_and_preserves_hardlink_and_partial_contracts(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(large_files, "_open_evidence", lambda *a: {"status": "partial", "opened": {}, "examined": 0, "errors": 0, "open_deleted_allocated_bytes": 0, "open_deleted_files": 0})
        monkeypatch.setattr(large_files, "_swap_evidence", lambda: {"status": "unavailable", "paths": set(), "identities": set()})
        monkeypatch.setattr(
            large_files,
            "decide_file",
            lambda row: decide_file(
                {**row, "path": str(Path("/fixture") / Path(row["path"]).relative_to(tmp_path))}
            ),
        )

        cache_file = _make_file(tmp_path / ".cache" / "copy.bin", 2048)
        backup_alias = tmp_path / "backups" / "copy.bin"
        backup_alias.parent.mkdir(parents=True, exist_ok=True)
        os.link(cache_file, backup_alias)

        vanished_item = {
            "path": str(tmp_path / "vanished.bin"),
            "non_utf8": False,
            "logical_bytes": 4096,
            "allocated_bytes": 4096,
            "device": 0,
            "inode": 99999999,
            "nlink": 1,
            "uid": 1000,
            "mtime_ns": 1,
            "observed_paths": [str(tmp_path / "vanished.bin")],
        }
        valid_item = _item_from_path(
            cache_file, observed_paths=[str(cache_file), str(backup_alias)]
        )
        payload = _large_files_payload(
            [vanished_item, valid_item],
            status="partial",
            complete=False,
            budget_exhausted=True,
            hardlink_paths_deduplicated=1,
        )

        fake = tmp_path / "fixos-native"
        monkeypatch.setattr("fixos.diagnostics.native_scan.find_native_binary", lambda: fake)
        monkeypatch.setattr(
            "subprocess.run",
            lambda cmd, **_kw: MagicMock(
                stdout=json.dumps(_capabilities_payload() if cmd[1] == "capabilities" else payload)
            ),
        )

        report = analyze_large_files([tmp_path], min_bytes=100)
        assert report["scan"]["backend"] == "fixos-native"
        assert report["scan"]["native_version"] == "0.2.0"
        assert report["scan"]["status"] == "partial"
        assert report["scan"]["budget_exhausted"] is True
        assert report["scan"]["errors"] >= 1
        assert report["data_mutations"] == 0
        assert len(report["files"]) == 1
        row = report["files"][0]
        assert row["decision"] == "protected"
        assert row["rule_id"] == "BACKUP"
        assert row["decision_path"] == str(backup_alias)

    def test_falls_back_to_python_on_native_failure_and_renders_cli(
        self, monkeypatch, tmp_path
    ):
        _make_file(tmp_path / "archive.zip", 2048, b"PK\x03\x04")
        fake = tmp_path / "fixos-native"
        monkeypatch.setattr("fixos.diagnostics.native_scan.find_native_binary", lambda: fake)
        monkeypatch.setattr("subprocess.run", lambda *_a, **_kw: (_ for _ in ()).throw(OSError("exec failed")))

        runner = CliRunner()
        res_json = runner.invoke(storage, [str(tmp_path), "--min-mb", "0", "--json"])
        assert res_json.exit_code == 0
        parsed = json.loads(res_json.output)
        assert parsed["scan"]["backend"] == "python"
        assert len(parsed["files"]) == 1
        assert parsed["files"][0]["path"].endswith("archive.zip")

        res_table = runner.invoke(storage, [str(tmp_path), "--min-mb", "0", "--format", "table"])
        assert res_table.exit_code == 0
        assert "archive.zip" in res_table.output

    def test_parity_between_native_and_python_backends(self, monkeypatch, tmp_path):
        monkeypatch.setattr(large_files, "_open_evidence", lambda *a: {"status": "unavailable", "opened": {}, "examined": 0, "errors": 0, "open_deleted_allocated_bytes": 0, "open_deleted_files": 0})
        monkeypatch.setattr(large_files, "_swap_evidence", lambda: {"status": "unavailable", "paths": set(), "identities": set()})

        _make_file(tmp_path / "small.bin", 100)
        mid = _make_file(tmp_path / "nested" / "mid.gguf", 4096, b"GGUF" + b"\0" * 12)
        big = _make_file(tmp_path / "big.qcow2", 8192, b"QFI\xfb" + b"\0" * 12)
        os.link(mid, tmp_path / "mid_alias.gguf")
        (tmp_path / "big-link.qcow2").symlink_to(big)

        caps = probe_native_capabilities()
        if caps is None or "large-files" not in caps["commands"]:
            # Exercise the full fixos-scan/v1 subprocess contract deterministically on CI runners without fixos-native installed.
            fake = tmp_path / "fixos-native"
            monkeypatch.setattr("fixos.diagnostics.native_scan.find_native_binary", lambda: fake)

            def protocol_runner(cmd, **_kw):
                if cmd[1] == "capabilities":
                    return MagicMock(stdout=json.dumps(_capabilities_payload()))
                min_b, lim, max_ent = int(cmd[2]), int(cmd[3]), int(cmd[4])
                roots_arg = [Path(r) for r in cmd[6:]]
                inv = _inventory(roots_arg, min_b, lim, 1e12, max_ent)
                items = [
                    _item_from_path(Path(p), observed_paths=inv["aliases"][(info.st_dev, info.st_ino)])
                    for _sz, p, info in inv["files"]
                ]
                payload = {
                    "protocol": PROTOCOL,
                    "version": "0.2.0",
                    "status": inv["status"],
                    "complete": inv["status"] == "complete",
                    "budget_exhausted": inv["budget_exhausted"],
                    "entries_scanned": inv["entries_scanned"],
                    "large_paths": inv["large_paths"],
                    "unique_large_files": inv["unique_large_files"],
                    "hardlink_paths_deduplicated": inv["hardlink_paths_deduplicated"],
                    "symlinks_skipped": inv["symlinks_skipped"],
                    "mounts_skipped": inv["mounts_skipped"],
                    "pseudo_filesystems_skipped": inv["pseudo_filesystems_skipped"],
                    "errors": inv["errors"],
                    "error_samples": inv["error_samples"],
                    "files": items,
                }
                return MagicMock(stdout=json.dumps(payload))

            monkeypatch.setattr("subprocess.run", protocol_runner)

        native_report = analyze_large_files([tmp_path], min_bytes=100, limit=10, native=True)
        python_report = analyze_large_files([tmp_path], min_bytes=100, limit=10, native=False)

        assert native_report["scan"]["backend"] == "fixos-native"
        assert python_report["scan"]["backend"] == "python"
        assert native_report["scan"]["status"] == python_report["scan"]["status"] == "complete"
        assert native_report["scan"]["unique_large_files"] == python_report["scan"]["unique_large_files"] == 2
        assert native_report["scan"]["symlinks_skipped"] == python_report["scan"]["symlinks_skipped"] == 1

        def strip_age(rows):
            return [{k: v for k, v in row.items() if k not in {"age_days", "observed_paths"}} | {"observed_paths": sorted(row["observed_paths"])} for row in rows]
        assert strip_age(native_report["files"]) == strip_age(python_report["files"])
        assert native_report["groups"] == python_report["groups"]
