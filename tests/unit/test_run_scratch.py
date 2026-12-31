import json
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest
from click.testing import CliRunner

from fixos.cli.run_scratch_cmd import run_scratch
from fixos.diagnostics import run_scratch as scratch

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX owners and links")
NOW = datetime.now(timezone.utc)


@pytest.fixture(autouse=True)
def no_processes(monkeypatch):
    monkeypatch.setattr(scratch, "active_paths", lambda: (set(), []))


def make_run(checkout, number, *, age=30, status="succeeded", names=("pytest-of-dev",), **changes):
    run = checkout / ".subactor/cache/execution" / f"{number:032x}"
    for name in names:
        (run / "tmp" / name / "case").mkdir(parents=True)
        (run / "tmp" / name / "case/data").write_bytes(b"x" * 50_000)
    record = {
        "schema": scratch.SCHEMA,
        "run_id": run.name,
        "status": status,
        "finished_at": (NOW - timedelta(days=age)).isoformat(),
        **changes,
    }
    (run / "context.json").write_text(json.dumps(record))
    return run


def listed(report):
    return {item["path"] for item in report["items"]}


def test_only_known_test_directories_of_old_finished_runs_are_listed(tmp_path):
    repo = tmp_path / "org/repo"
    old = make_run(repo, 1, names=("pytest-of-dev", "app-pytest-1a", "playwright-artifacts-x", "app-store"))
    linked = make_run(repo / ".worktrees/ticket-1", 2)
    archived = make_run(repo / ".subactor/recovery/ticket-0", 3)
    make_run(repo, 4, age=2)
    make_run(repo, 5, status="running")
    make_run(repo, 6, run_id="0" * 32)
    make_run(repo, 7, schema="other/v1")
    make_run(repo, 8, finished_at="2020-01-01T00:00:00")
    (make_run(repo, 9) / "context.json").write_text("{")

    report = scratch.scan_runs(tmp_path)

    assert listed(report) == {
        str(old / "tmp/pytest-of-dev"),
        str(old / "tmp/app-pytest-1a"),
        str(old / "tmp/playwright-artifacts-x"),
        str(linked / "tmp/pytest-of-dev"),
        str(archived / "tmp/pytest-of-dev"),
    }
    assert report["kept"] == [{"path": str(old / "tmp/app-store"), "reason": "other-name"}]
    assert (report["runs"], report["recent"], report["unproven"]) == (9, 1, 5)
    assert report["bytes"] >= 5 * 50_000
    # The same runs are found from the organisation folder and from the repository.
    assert listed(scratch.scan_runs(repo.parent)) == listed(scratch.scan_runs(repo)) == listed(report)


def test_links_are_not_followed(tmp_path):
    outside = tmp_path / "outside"
    run = make_run(outside, 1)
    root = tmp_path / "work"
    (root / "repo/.subactor/cache").mkdir(parents=True)
    (root / "repo/.subactor/cache/execution").symlink_to(run.parent)
    (root / "alias").symlink_to(outside)
    own = make_run(root / "own", 2, names=("app-store",))
    (own / "tmp/pytest-of-dev").symlink_to(run)
    assert scratch.scan_runs(root)["items"] == []


def test_shared_files_do_not_count_as_freed(tmp_path):
    run = make_run(tmp_path / "repo", 1)
    before = scratch.scan_runs(tmp_path)["bytes"]
    os.link(run / "tmp/pytest-of-dev/case/data", tmp_path / "other-name")
    assert scratch.scan_runs(tmp_path)["bytes"] <= before - 50_000


def test_removal_keeps_the_record_and_link_targets(tmp_path):
    target = tmp_path / "keep"
    target.mkdir()
    (target / "file").write_text("x")
    run = make_run(tmp_path / "repo", 1, names=("pytest-of-dev", "app-store"))
    (run / "tmp/pytest-of-dev/link").symlink_to(target)
    locked = run / "tmp/pytest-of-dev/case"
    locked.chmod(0o500)

    results = list(scratch.remove_runs(scratch.scan_runs(tmp_path)))

    assert [error for _, error in results] == [""]
    assert os.listdir(run / "tmp") == ["app-store"]
    assert (run / "context.json").is_file()
    assert (target / "file").read_text() == "x"


def test_a_directory_without_any_permission_is_removed(tmp_path):
    run = make_run(tmp_path / "repo", 1)
    (run / "tmp/pytest-of-dev/case").chmod(0)
    results = list(scratch.remove_runs(scratch.scan_runs(tmp_path)))
    assert [error for _, error in results] == [""]
    assert not (run / "tmp/pytest-of-dev").exists()


def test_used_or_changed_directories_stay(tmp_path, monkeypatch):
    used = make_run(tmp_path / "repo", 1)
    changed = make_run(tmp_path / "repo", 2)
    report = scratch.scan_runs(tmp_path)
    assert len(report["items"]) == 2
    make_record = json.loads((changed / "context.json").read_text())
    (changed / "context.json").write_text(json.dumps({**make_record, "status": "running"}))
    inside = used / "tmp/pytest-of-dev/case/data"
    monkeypatch.setattr(scratch, "active_paths", lambda: ({inside}, []))

    assert all(error for _, error in scratch.remove_runs(report))
    assert inside.is_file() and (changed / "tmp/pytest-of-dev/case/data").is_file()
    assert scratch.scan_runs(tmp_path)["kept"][0]["reason"] == "in-use"


def test_command_shows_first_and_removes_only_on_request(tmp_path):
    run = make_run(tmp_path / "repo", 1)
    call = CliRunner().invoke
    assert "Niczego nie usunięto" in call(run_scratch, [str(tmp_path)]).output
    assert json.loads(call(run_scratch, [str(tmp_path), "--json"]).output)["items"]
    assert "Niczego nie usunięto" in call(run_scratch, [str(tmp_path), "--apply"], input="n\n").output
    for wrong in (["--json", "--apply"], ["--yes"], ["--days", "0"]):
        assert call(run_scratch, [str(tmp_path), *wrong]).exit_code == 2
    assert (run / "tmp/pytest-of-dev").is_dir()

    result = call(run_scratch, [str(tmp_path), "--apply", "--yes"])
    assert result.exit_code == 0 and "Usunięto 1 katalogów" in result.output
    assert os.listdir(run / "tmp") == []
