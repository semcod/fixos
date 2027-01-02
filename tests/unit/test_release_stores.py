"""Superseded program releases: what may be removed, and when nothing may."""

import json
import os
import time
from pathlib import Path

import pytest
from click.testing import CliRunner

from fixos.cli._cleanup_releases import cleanup_superseded_releases
from fixos.cli.cleanup_cmd import cleanup_services
from fixos.cli.main import cli
from fixos.diagnostics import release_stores
from tests.unit.test_auto_target_and_problems import _auto


def _name(index: int) -> str:
    return f"{index:02x}" * 20


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A home with one store of nine old releases; a higher index is newer."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(release_stores, "_processes", set)
    monkeypatch.setattr(release_stores, "_output", lambda *_args, **_kwargs: b"")
    monkeypatch.setattr(
        release_stores, "CONFIGURATION_ROOTS", (".config", ".local/bin")
    )
    store = tmp_path / ".local/share/tool/releases"
    for index in range(1, 10):
        release = store / _name(index)
        (release / "src").mkdir(parents=True)
        (release / "src" / "data").write_bytes(b"x" * 5000)
        stamp = time.time() - (40 - index) * 86400
        os.utime(release, (stamp, stamp))
    return tmp_path


def _store(home: Path) -> Path:
    return home / ".local/share/tool/releases"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _removable(home: Path) -> set[str]:
    used, _ = release_stores.used_revisions(home)
    return set(release_stores.plan_store(_store(home), used)["removable"])


def _run(*arguments: str):
    return CliRunner().invoke(cleanup_services, ["--releases-old", *arguments])


def test_a_release_named_by_another_program_stays(home):
    store = _store(home)
    _write(
        home / ".config/other/watch.json",
        json.dumps({"observer": f"{store / _name(1)}/bin/x"}),
    )
    _write(
        home / ".config/systemd/user/a.service.d/9.conf",
        f"Environment=REVISION={_name(2)}\n",
    )
    _write(
        home / ".local/share/neighbour/condition.json",
        json.dumps({"runtime": str(store / _name(3))}),
    )
    (home / ".local/bin").mkdir(parents=True)
    (home / ".local/bin/tool").symlink_to(store / _name(4) / "src" / "data")

    assert _removable(home) == {_name(5), _name(6)}


def test_processes_and_containers_protect_a_release(home, monkeypatch):
    monkeypatch.setattr(release_stores, "_processes", lambda: {_name(1)})
    monkeypatch.setattr(
        release_stores,
        "_output",
        lambda command, **_kwargs: {
            "ps": b"c1",
            "inspect": f'"/x/releases/{_name(2)}"'.encode(),
        }.get(command[1], b""),
    )
    assert _removable(home) == {_name(index) for index in range(3, 7)}


def test_young_releases_and_git_worktrees_stay(home):
    _write(_store(home) / _name(1) / ".git", "gitdir: elsewhere")
    os.utime(_store(home) / _name(1), (1, 1))
    used: set[str] = set()
    plan = release_stores.plan_store(_store(home), used, min_age_days=37.5)
    assert plan["removable"] == [_name(2)]
    assert plan["kept"][_name(1)] == "kopia robocza Git"


def test_only_directories_named_releases_are_stores(home):
    for index in range(1, 10):
        (home / ".local/share/editor/workspaceStorage" / _name(index)).mkdir(
            parents=True
        )
    assert release_stores.find_stores(home) == [_store(home)]


def test_removal_needs_exactly_one_store(home):
    assert _run("--yes").exit_code == 2
    assert _run("--yes", "--match", "missing").exit_code == 2
    assert _run("--json").exit_code == 0
    assert _run("--match", "tool/releases", "--yes", "--dry-run").exit_code == 0
    assert len(list(_store(home).iterdir())) == 9


def test_removal_handles_read_only_directories(home):
    (_store(home) / _name(1) / "src").chmod(0o500)
    result = _run("--match", "tool/releases", "--yes", "--json")
    assert result.exit_code == 0, result.output
    assert set(json.loads(result.output)["removed"]) == {
        _name(index) for index in range(1, 7)
    }
    assert {path.name for path in _store(home).iterdir()} == {
        _name(index) for index in (7, 8, 9)
    }


def test_an_incomplete_search_removes_nothing(home, monkeypatch):
    def fail(*_args, **_kwargs):
        raise release_stores.SearchIncomplete("docker nie odpowiedział")

    monkeypatch.setattr(release_stores, "_containers", fail)
    result = _run("--match", "tool/releases", "--yes")
    assert result.exit_code == 1
    assert "Nic nie usunięto" in result.output
    assert len(list(_store(home).iterdir())) == 9


def test_a_search_without_time_left_is_incomplete(home):
    _write(home / ".config/a.json", "{}")
    with pytest.raises(release_stores.SearchIncomplete):
        release_stores.used_revisions(home, max_seconds=-1)


def test_auto_stage_leaves_releases_of_the_last_month(home, capsys):
    cleanup_superseded_releases(dry_run=True, yes=True)
    assert len(list(_store(home).iterdir())) == 9
    for index in (6, 7, 8, 9):
        os.utime(_store(home) / _name(index), (time.time() - 20 * 86400,) * 2)
    cleanup_superseded_releases(dry_run=False, yes=True)
    left = {path.name for path in _store(home).iterdir()}
    assert left == {_name(index) for index in (6, 7, 8, 9)}
    assert "Usunięto starych wydań: 5" in capsys.readouterr().out


def test_auto_stage_skips_after_an_incomplete_search(home, monkeypatch, capsys):
    def fail(*_args, **_kwargs):
        raise release_stores.SearchIncomplete("zabrakło czasu")

    monkeypatch.setattr(release_stores, "used_revisions", fail)
    cleanup_superseded_releases(dry_run=False, yes=True)
    assert len(list(_store(home).iterdir())) == 9
    assert "pominięto" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("free_gb", "option", "runs"), [(1, [], True), (1, ["--no-releases"], False), (90, [], False)]
)
def test_auto_runs_the_stage_only_below_the_target(monkeypatch, release_stage, free_gb, option, runs):
    _auto(monkeypatch, free_bytes=free_gb * 1024**3, problems=[])
    result = CliRunner().invoke(cli, ["auto", "--json", "--no-banner", *option])
    assert result.exit_code == 0, result.output
    assert release_stage.called is runs
    assert ("releases-old" in json.loads(result.stdout)["steps_executed"]) is runs
