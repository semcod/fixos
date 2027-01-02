"""Abandoned profiles of headless Chrome: what is removed and what must stay."""

from __future__ import annotations

import os
import sqlite3
import time
from contextlib import closing

import pytest

from fixos.cli import _auto_cleanup as auto
from fixos.diagnostics import browser_scratch as scratch

pytestmark = pytest.mark.skipif(not hasattr(os, "getuid"), reason="POSIX only")
OLD = time.time() - 3 * 86400


@pytest.fixture
def home(tmp_path):
    path = tmp_path / "home"
    for root in scratch.ROOTS:
        (path / root).mkdir(parents=True)
    return path


@pytest.fixture
def proc(tmp_path):
    entry = tmp_path / "proc" / "100"
    (entry / "fd").mkdir(parents=True)
    (entry / "cmdline").write_bytes(b"sleep\0001\0")
    return entry.parent


def age(tree, when=OLD):
    for parent, _, files in os.walk(tree, topdown=False):
        for name in files:
            os.utime(os.path.join(parent, name), (when, when))
        os.utime(parent, (when, when))


def profile(home, name, root=scratch.ROOTS[0], when=OLD):
    path = home / root / name
    (path / "Default").mkdir(parents=True)
    (path / "Default" / "data").write_bytes(b"x" * 8192)
    age(path, when)
    return path


def table(path, name, rows):
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(f"CREATE TABLE {name} (value TEXT)")
        connection.executemany(f"INSERT INTO {name} VALUES (?)", [("x",)] * rows)


def found(home, proc):
    return {item["path"] for item in scratch.scan(home, proc=proc)}


def test_old_profiles_of_both_roots_are_found_with_their_size(home, proc):
    expected = {profile(home, "scoped_dirAAAAAA", root) for root in scratch.ROOTS}
    items = scratch.scan(home, proc=proc)
    assert {item["path"] for item in items} == expected
    assert all(item["size_bytes"] >= 8192 for item in items)


def test_recent_and_foreign_names_stay(home, proc):
    profile(home, "scoped_dirRECENT", when=time.time())
    partly = profile(home, "scoped_dirPARTLY")
    os.utime(partly / "Default" / "data")
    profile(home, "Default")
    profile(home, "my-scoped_dirX")
    assert found(home, proc) == set()


def test_a_profile_named_by_a_process_protects_its_cache_too(home, proc):
    for root in scratch.ROOTS:
        profile(home, "scoped_dirACTIVE", root)
    (proc / "100" / "cmdline").write_bytes(
        b"chrome\0--user-data-dir=/h/.config/google-chrome-headless/scoped_dirACTIVE\0"
    )
    assert found(home, proc) == set()


def test_an_open_file_protects_the_profile(home, proc):
    path = profile(home, "scoped_dirOPENED")
    (proc / "100" / "fd" / "3").symlink_to(path / "Default" / "data")
    assert found(home, proc) == set()


def test_nothing_is_offered_when_processes_are_unknown(home, tmp_path):
    profile(home, "scoped_dirAAAAAA")
    (tmp_path / "empty").mkdir()
    assert found(home, tmp_path / "empty") == set()
    assert found(home, tmp_path / "missing") == set()


@pytest.mark.parametrize(("file", "name"), [("Login Data", "logins"), ("Cookies", "cookies")])
def test_saved_passwords_and_cookies_stay(home, proc, file, name):
    kept, empty = profile(home, "scoped_dirKEPT"), profile(home, "scoped_dirEMPTY")
    table(kept / "Default" / file, name, 1)
    table(empty / "Default" / file, name, 0)
    age(kept)
    age(empty)
    assert found(home, proc) == {empty}


def test_an_unreadable_account_database_stays(home, proc):
    path = profile(home, "scoped_dirBROKEN")
    (path / "Default" / "Cookies").write_bytes(b"not a database")
    age(path)
    assert found(home, proc) == set()


def test_links_are_never_followed(home, proc, tmp_path):
    target = tmp_path / "private"
    target.mkdir()
    (target / "data").write_text("keep")
    age(target)
    (home / scratch.ROOTS[0] / "scoped_dirLINK").symlink_to(target)
    path = profile(home, "scoped_dirINSIDE")
    (path / "link").symlink_to(target)
    os.utime(path / "link", (OLD, OLD), follow_symlinks=False)
    os.utime(path, (OLD, OLD))
    assert scratch.remove(home, proc=proc)[0] == 1
    assert (target / "data").read_text() == "keep"


def test_a_linked_root_is_ignored(home, proc, tmp_path):
    root = home / scratch.ROOTS[0]
    profile(home, "scoped_dirAAAAAA")
    root.rename(tmp_path / "elsewhere")
    root.symlink_to(tmp_path / "elsewhere")
    assert found(home, proc) == set()


def test_removal_scans_again_and_reports_errors(home, proc, monkeypatch):
    first, second = profile(home, "scoped_dirAAAAAA"), profile(home, "scoped_dirBBBBBB")
    real = scratch.shutil.rmtree

    def rmtree(path):
        if path == first:
            raise PermissionError("denied")
        real(path)

    monkeypatch.setattr(scratch.shutil, "rmtree", rmtree)
    removed, freed, errors = scratch.remove(home, proc=proc)
    assert (removed, len(errors)) == (1, 1)
    assert freed >= 8192
    assert first.exists()
    assert not second.exists()


def test_auto_shows_one_row_and_removes_only_on_a_real_run(home, proc, monkeypatch, capsys):
    paths = [profile(home, f"scoped_dir{index:06}") for index in range(3)]
    assert [item["path"] for item in auto.preview_disk_candidates(home, proc=proc)["removable"]] == [
        auto.BROWSER_SCRATCH
    ]
    monkeypatch.setattr(auto.Path, "home", lambda: home)
    monkeypatch.setattr(scratch, "names_in_use", lambda _proc: set())
    auto.cleanup_additional_caches(dry_run=True, yes=True)
    assert all(path.exists() for path in paths)
    assert "rm -rf google-chrome" not in capsys.readouterr().out
    auto.cleanup_additional_caches(dry_run=False, yes=True)
    assert not any(path.exists() for path in paths)
    assert "usunięto 3 katalogów" in capsys.readouterr().out
