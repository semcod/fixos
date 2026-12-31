"""The directory map finds small files, stays bounded and names its gaps."""

from __future__ import annotations

import json
import shutil
import sys

import pytest
from click.testing import CliRunner

from fixos.cli.main import cli
from fixos.diagnostics import directory_usage as usage
from fixos.diagnostics import service_scanner as scanner

pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or not shutil.which("du"), reason="needs du"
)
KB = 1024


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "root"
    many = root / "work" / "project" / "cache" / "deep"
    many.mkdir(parents=True)
    for number in range(50):
        (many / str(number)).write_bytes(b"x" * 8 * KB)
    (root / "work" / "other").mkdir()
    (root / "work" / "other" / "file").write_bytes(b"x" * 200 * KB)
    (root / "work" / "direct").write_bytes(b"x" * 200 * KB)
    (root / "link").symlink_to(many)
    return root


def _rows(report):
    return {row["path"]: row for row in report["directories"]}


def test_many_small_files_are_found_and_parents_do_not_repeat_them(tree):
    report = usage.measure_directories(tree, min_bytes=100 * KB)
    rows = _rows(report)
    work, project = tree / "work", tree / "work" / "project"
    assert set(rows) == {str(work), str(project / "cache" / "deep"), str(work / "other")}
    assert rows[str(project / "cache" / "deep")]["allocated_bytes"] >= 400 * KB
    assert rows[str(work)]["allocated_bytes"] >= 800 * KB
    link = (tree / "link").lstat().st_blocks * 512  # A long target can need its own block.
    assert report["measured_bytes"] == rows[str(work)]["allocated_bytes"] + link
    assert report["status"] == "complete" and report["incomplete"] == []
    assert not any(row["at_least"] for row in rows.values())


def test_parts_without_time_are_named(tree):
    report = usage.measure_directories(tree, min_bytes=100 * KB, max_seconds=0)
    assert report["status"] == "partial"
    assert {row["path"]: row["status"] for row in report["incomplete"]} == {
        str(tree / "work" / name): "not-measured" for name in ("project", "other")
    }
    assert _rows(report)[str(tree / "work")]["at_least"]


def test_a_stopped_du_keeps_its_finished_directories(tree, monkeypatch):
    part = tree / "work" / "project"
    killed = []

    class StoppedDu:
        def __init__(self, argv, **_kwargs):
            assert argv[-7:] == ["du", "-x", "-k", "-d", "2", "--", str(part)]

        def communicate(self, timeout=None):
            if not killed:
                raise usage.subprocess.TimeoutExpired("du", timeout)
            return f"100\t{part}/a/b\n150\t{part}/a\n50\t{part}/c\n9".encode(), None

        def kill(self):
            killed.append(True)

    monkeypatch.setattr(usage.subprocess, "Popen", StoppedDu)
    sizes, status = usage._du(part, 2, usage.time.monotonic() + 60)
    assert status == "timed-out"
    assert sizes[part] == 200 * KB


def test_missing_du_is_a_clear_error(tree, monkeypatch):
    monkeypatch.setattr(usage.shutil, "which", lambda _: None)
    result = CliRunner().invoke(cli, ["dirs", str(tree)])
    assert result.exit_code == 1 and "du" in result.output


def test_command_prints_text_and_json(tree):
    text = CliRunner().invoke(cli, ["dirs", str(tree), "--min-gb", "0.0001", "--limit", "1"])
    assert text.exit_code == 0, text.output
    assert "work" in text.output and "… i 2 mniejszych" in text.output
    assert "niczego nie usuwa" in text.output
    result = CliRunner().invoke(cli, ["dirs", str(tree), "--json"])
    assert json.loads(result.output)["schema"] == usage.SCHEMA


def test_ai_ide_roots_keep_their_own_names(tmp_path, monkeypatch):
    names = ("Cursor", "Windsurf")
    kind = scanner.ServiceType.AI_IDE_STATE
    for name in names:
        (tmp_path / name).mkdir()

    def analyze(self, service_type, path):
        name = path.rsplit("/", 1)[1]
        return scanner.ServiceDataInfo(
            service_type=service_type, name=name, path=path, size_mb=1000, size_gb=1.0,
            description="", can_cleanup=False, cleanup_command="", preview_command="",
            safe_to_cleanup=False, risk_level="review",
        )

    monkeypatch.setitem(
        scanner.ServiceDataScanner.SERVICE_PATHS, kind, [str(tmp_path / name) for name in names]
    )
    monkeypatch.setattr(scanner.ServiceDataScanner, "_analyze_service_path", analyze)
    found = scanner.ServiceDataScanner(threshold_mb=500).scan_service(kind)
    assert [item.name for item in found] == list(names)
