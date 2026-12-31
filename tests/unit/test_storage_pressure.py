"""Tests for the storage steps on a private directory that plays the role of /tmp."""

from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest

from fixos.diagnostics import storage_pressure as storage
from fixos.uriflow import builtin_flows, run_flow

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="needs /proc")
_GARBAGE = "garbage-8aa5994f-aeba-46c4-88c3-8fbee6e74460"


def _old_tree(path, files=3, hours=48):
    path.mkdir(parents=True)
    for index in range(files):
        (path / f"{index}.txt").write_text("x")
    stamp = time.time() - hours * 3600
    for item in (*path.iterdir(), path):
        os.utime(item, (stamp, stamp))
    return path


@pytest.fixture
def temporary(tmp_path, monkeypatch):
    """A temporary directory with old test runs, an unknown directory and fresh runs."""
    base = tmp_path / "tmp"
    base.mkdir()
    monkeypatch.setattr(storage.tempfile, "gettempdir", lambda: str(base))
    runs = base / "pytest-of-me"
    _old_tree(runs / "pytest-1", files=20)
    for number in (2, 3, 4):
        _old_tree(runs / f"pytest-{number}", hours=0)
    _old_tree(base / "someones-work", files=30)
    return base


def _run(base, **options):
    report = run_flow(
        builtin_flows()["storage"], overrides={"path": str(base), "sample_seconds": 0}, **options
    )
    return report, {record["id"]: record.get("result") for record in report["steps"]}


def test_preview_names_the_cause_and_removes_nothing(temporary):
    report, steps = _run(temporary)

    assert report["status"] == "completed" and not report["applied"]
    listed = {os.path.basename(d["path"]): d for d in steps["consumers"]["targets"][0]["directories"]}
    assert listed["someones-work"]["files"] == 31  # 30 files and the directory itself
    verdicts = {os.path.basename(d["path"]): d["verdict"] for d in steps["classify"]["directories"]}
    assert verdicts["someones-work"] == "review"
    assert verdicts["pytest-1"] == "removable"
    assert [item["path"] for item in steps["plan"]["items"]] == [str(temporary / "pytest-of-me/pytest-1")]
    assert steps["plan"]["files"] == 21
    assert (temporary / "pytest-of-me/pytest-1").is_dir()


def test_apply_removes_only_the_planned_directory(temporary):
    report, steps = _run(temporary, apply=True, confirm=lambda *_: True)

    assert report["applied"] and steps["apply"]["removed"] == 1
    assert steps["verify"]["filesystems"][0]["path"] == str(temporary)
    assert sorted(p.name for p in (temporary / "pytest-of-me").iterdir()) == ["pytest-2", "pytest-3", "pytest-4"]
    assert (temporary / "someones-work").is_dir()


def test_apply_keeps_a_directory_that_changed_after_the_plan(temporary):
    run = temporary / "pytest-of-me/pytest-1"

    def replace(*_):
        run.rename(temporary / "moved")
        _old_tree(run)
        return True

    _, steps = _run(temporary, apply=True, confirm=replace)
    assert steps["apply"]["items"][0]["status"] == "changed-or-in-use"
    assert run.is_dir()


@pytest.mark.parametrize("how", ["cwd", "argument", "environment"])
def test_a_directory_named_by_a_process_is_kept(temporary, how):
    run = temporary / "pytest-of-me/pytest-1"
    command = [sys.executable, "-c", "import sys; print(1, flush=True); sys.stdin.read()"]
    options = {"cwd": run} if how == "cwd" else {}
    if how == "argument":
        command.append(f"--base={run}/0.txt")
    if how == "environment":
        options["env"] = {**os.environ, "WORK": str(run)}
    child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, **options)
    try:
        child.stdout.readline()
        assert child.pid in {u["pid"] for u in storage._users_of(str(run), storage.process_references(str(temporary)))}
        assert _run(temporary)[1]["plan"]["count"] == 0
    finally:
        child.communicate()


def test_apply_needs_the_plan_of_the_same_run(temporary):
    with pytest.raises(ValueError):
        storage.apply({}, {})
    planned = _run(temporary)[1]["plan"]
    planned["items"][0]["path"] = str(temporary / "someones-work")
    with pytest.raises(ValueError):
        storage.apply({}, {"fixos://storage/plan": planned})


def test_nothing_is_removable_when_processes_are_hidden(temporary, monkeypatch):
    monkeypatch.setattr(storage, "process_references", lambda _base: None)
    _, steps = _run(temporary)
    assert steps["plan"]["count"] == 0
    assert not steps["consumers"]["targets"][0]["processes_visible"]


def test_names_that_only_look_like_tests_are_not_leftovers():
    accepted = ["pytest-of-me", "pytest-of-me/pytest-4", f"pytest-of-me/{_GARBAGE}", "pip-build-env-x"]
    rejected = ["pytest", "work/pytest-of-me", "pytest-of-me/notes", "oqllm-data", "heyasa-pytest-1/x"]
    assert all(storage._LEFTOVER.fullmatch(name) for name in accepted)
    assert not any(storage._LEFTOVER.fullmatch(name) for name in rejected)


def test_map_counts_hard_links_once_and_reports_lack_of_time(tmp_path):
    first = tmp_path / "a" / "file"
    first.parent.mkdir()
    first.write_bytes(b"x" * 10_000)
    os.link(first, tmp_path / "a" / "again")
    tree = storage.map_tree(str(tmp_path), 10)
    assert tree["nodes"][str(tmp_path)]["files"] == 2  # directory `a` and one file
    assert not tree["timed_out"]

    late = storage.map_tree(str(tmp_path), -1)
    assert late["timed_out"] and str(tmp_path) in late["incomplete"]


def test_file_limit_can_be_the_problem_while_space_is_free(monkeypatch, tmp_path):
    real = os.statvfs(tmp_path)

    class Stat:
        f_files, f_ffree, f_favail = 1000, 20, 20

        def __getattr__(self, name):
            return getattr(real, name)

    usage = storage.psutil.disk_usage(str(tmp_path))
    monkeypatch.setattr(storage.psutil, "disk_usage", lambda _p: usage._replace(percent=10.0))
    monkeypatch.setattr(storage.os, "statvfs", lambda _p: Stat())
    row = storage.observe({"path": str(tmp_path), "sample_seconds": 0}, {})["filesystems"][0]
    assert (row["limiting"], row["level"]) == ("files", "critical")


def test_unmeasured_disk_directories_are_named(monkeypatch, tmp_path):
    def measured(root, **_options):
        return {
            "directories": [],
            "incomplete": [
                {"path": str(root / "github/semcod"), "status": "not-measured"},
                {"path": str(root / "private"), "status": "unreadable-parts"},
            ],
        }

    monkeypatch.setattr("fixos.diagnostics.directory_usage.measure_directories", measured)
    assert storage._disk_consumers(str(tmp_path), 5, 1) == ([], [str(tmp_path / "github")])
