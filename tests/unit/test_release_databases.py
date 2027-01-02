"""A release that only a database names."""

import os
import sqlite3
import time
from contextlib import closing

import pytest

from fixos.diagnostics import release_stores


def _name(index: int) -> str:
    return f"{index:02x}" * 20


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A home with one store of five old releases."""
    monkeypatch.setattr(release_stores, "_processes", set)
    monkeypatch.setattr(release_stores, "_output", lambda *_args, **_kwargs: b"")
    monkeypatch.setattr(release_stores, "CONFIGURATION_ROOTS", (".config",))
    for index in range(1, 6):
        release = tmp_path / ".local/share/tool/releases" / _name(index)
        release.mkdir(parents=True)
        stamp = time.time() - (40 - index) * 86400
        os.utime(release, (stamp, stamp))
    return tmp_path


def _removable(home):
    used, _ = release_stores.used_revisions(home)
    return set(release_stores.plan_store(home / ".local/share/tool/releases", used)["removable"])


def test_a_database_protects_a_release(home, monkeypatch):
    database = home / ".local/share/other/state.sqlite3"
    database.parent.mkdir(parents=True)
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("CREATE TABLE runtime (path TEXT)")
        connection.execute("INSERT INTO runtime VALUES (?)", (str(home / ".local/share/tool/releases" / _name(1)),))
        connection.commit()
    assert _name(1) not in _removable(home)
    monkeypatch.setattr(release_stores, "_MAX_DATABASE_BYTES", 10)
    assert _name(1) in _removable(home)


def test_an_empty_database_is_no_error(home):
    (home / ".config").mkdir()
    (home / ".config/a.db").write_bytes(b"")
    assert _removable(home) == {_name(1), _name(2)}
