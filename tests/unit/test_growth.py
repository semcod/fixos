"""Directories whose similar entries multiply."""

import json
import os
import time

from click.testing import CliRunner

from fixos.cli.dirs_cmd import dirs
from fixos.diagnostics.growth import find_growth, name_pattern


def _fill(directory, names, days):
    """Create entries with ages spread evenly over the given days."""
    directory.mkdir(parents=True)
    now = time.time()
    for index, name in enumerate(names):
        path = directory / name
        path.mkdir() if "." not in name else path.write_text("")
        age = days * 86400 * index / len(names)
        os.utime(path, (now - age, now - age))


def _chrome(index):
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return f"scoped_dir{letters[index % 26]}{index:03d}xy"


def test_name_pattern_hides_counters_hashes_and_random_ends():
    assert name_pattern("hg-ticket-17.json") == name_pattern("hg-ticket-9.json") == "hg-ticket-#.json"
    assert name_pattern("ab" * 32 + ".json") == "#.json"
    assert name_pattern("scoped_dirXk3Qm9") == name_pattern("scoped_dirabCDef")
    assert name_pattern("config") == "config"


def test_abandoned_chrome_profiles_are_found(tmp_path):
    _fill(tmp_path / "google-chrome-headless", [_chrome(index) for index in range(600)], 6)
    report = find_growth([tmp_path])
    assert [group["pattern"] for group in report["groups"]] == ["scoped_d*"]
    assert report["groups"][0]["entries"] == 600
    assert 90 <= report["groups"][0]["per_day"] <= 110
    assert report["unfinished"] == 0


def test_one_job_and_slow_growth_are_left_out(tmp_path):
    _fill(tmp_path / "unpacked", [f"{index}.blob" for index in range(500)], 0.5)
    _fill(tmp_path / "slow", [f"{index}.log" for index in range(500)], 400)
    assert find_growth([tmp_path])["groups"] == []


def test_a_large_directory_is_sampled(tmp_path, monkeypatch):
    monkeypatch.setattr("fixos.diagnostics.growth._MAX_STAT", 100)
    _fill(tmp_path / "evidence", [f"{index}.json" for index in range(1000)], 10)
    group = find_growth([tmp_path])["groups"][0]
    assert group["sampled"] and group["entries"] == 1000
    assert 90 <= group["per_day"] <= 110


def test_the_time_limit_is_reported(tmp_path):
    assert find_growth([tmp_path], max_seconds=0)["unfinished"] == 1


def test_cli_shows_growth_and_changes_nothing(tmp_path):
    _fill(tmp_path / "runs", [f"run-{index}.json" for index in range(400)], 4)
    result = CliRunner().invoke(dirs, [str(tmp_path), "--growth"])
    assert result.exit_code == 0, result.output
    assert "run-#.json" in result.output
    parsed = json.loads(CliRunner().invoke(dirs, [str(tmp_path), "--growth", "--json"]).output)
    assert parsed["groups"][0]["entries"] == 400
    assert len(list((tmp_path / "runs").iterdir())) == 400
