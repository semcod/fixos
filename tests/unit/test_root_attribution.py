import os
from pathlib import Path

import pytest

import fixos.diagnostics.root_attribution as root_attribution
from fixos.diagnostics.root_attribution import (
    attribute_root_usage,
    collect_root_attribution,
    inspect_journald,
    inspect_logrotate,
    inspect_syslog_rotation,
    plan_cleanup_candidates,
)


def _write(path: Path, size: int, *, mtime: float | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def _fake_root(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    _write(root / "usr/lib/tool.bin", 10_000)
    _write(root / "home/tom/model.bin", 5_000)
    _write(root / "var/log/syslog", 4_096)
    for index, mtime in enumerate((1_000, 2_000, 3_000, 4_000, 5_000, 6_000), start=1):
        _write(root / f"var/log/syslog.{index}.gz", 1_024, mtime=mtime)
    _write(root / "var/log/journal/machine/system.journal", 8_192)
    (root / "etc/logrotate.d").mkdir(parents=True)
    (root / "etc/logrotate.d/rsyslog").write_text(
        'weekly\nrotate 4\n\n"/var/log/syslog"\n{\n'
        "    rotate 4\n    weekly\n    compress\n    delaycompress\n"
        "    missingok\n    notifempty\n}\n",
        encoding="utf-8",
    )
    (root / "etc/systemd/journald.conf.d").mkdir(parents=True)
    (root / "etc/systemd/journald.conf.d/95-hostguard-retention.conf").write_text(
        "[Journal]\nSystemMaxUse=4K\nMaxRetentionSec=3day\n",
        encoding="utf-8",
    )
    return root


def test_attribution_reports_owners_and_unattributed_remainder(tmp_path):
    root = _fake_root(tmp_path)
    report = attribute_root_usage(
        root,
        filesystem={"used_bytes": 30_000, "total_bytes": 100_000},
    )

    owners = {owner["owner"]: owner for owner in report["owners"]}
    assert owners["usr"]["allocated_bytes"] >= 10_000
    assert owners["home"]["allocated_bytes"] >= 5_000
    assert owners["var"]["allocated_bytes"] >= 4_096 + 8_192
    assert owners["var"]["status"] == "complete"
    assert report["filesystem"]["used_bytes"] == 30_000
    assert report["attributed_bytes"] == sum(
        owner["allocated_bytes"] for owner in report["owners"]
    )
    assert report["unattributed_bytes"] == max(
        0, 30_000 - report["attributed_bytes"]
    )
    assert report["data_mutations"] == 0


def test_attribution_marks_missing_and_timed_out_scopes(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    missing = attribute_root_usage(root, deadline_seconds=5)
    assert all(owner["status"] == "missing" for owner in missing["owners"])
    assert {item["owner"] for item in missing["blocked_measurements"]} >= {"usr", "var"}

    (root / "usr").mkdir()
    _write(root / "usr/file.bin", 1_024)
    timed_out = attribute_root_usage(root, deadline_seconds=0)
    usr = next(owner for owner in timed_out["owners"] if owner["owner"] == "usr")
    assert usr["timed_out"] is True
    assert usr["status"] == "timed-out"
    assert usr["partial"] is True


def test_attribution_marks_permission_denied_without_failing(tmp_path, monkeypatch):
    root = tmp_path / "root"
    _write(root / "usr/ok.bin", 1_024)
    (root / "usr/blocked").mkdir()

    real_scandir = os.scandir

    def fake_scandir(path):
        if Path(path).name == "blocked":
            raise PermissionError(13, "denied", str(path))
        return real_scandir(path)

    monkeypatch.setattr(root_attribution.os, "scandir", fake_scandir)
    report = attribute_root_usage(root, deadline_seconds=5)

    usr = next(owner for owner in report["owners"] if owner["owner"] == "usr")
    assert usr["status"] == "permission-denied"
    assert usr["permission_denied"] == 1
    assert usr["partial"] is True
    assert usr["logical_bytes"] == 1_024


def test_logrotate_and_journald_effective_policy_is_parsed(tmp_path):
    root = _fake_root(tmp_path)
    logrotate = inspect_logrotate(root)
    assert logrotate["status"] == "complete"
    assert logrotate["effective"]["rotate"] == "4"
    assert "weekly" in logrotate["effective"]
    assert "compress" in logrotate["effective"]

    journald = inspect_journald(root)
    assert journald["status"] == "complete"
    assert journald["sizes"]["SystemMaxUse"] == 4 * 1024
    assert journald["effective"]["MaxRetentionSec"] == "3day"


def test_syslog_rotation_separates_attribution_from_reclaim_estimate(tmp_path):
    root = _fake_root(tmp_path)
    rotation = inspect_syslog_rotation(root)
    syslog = next(log for log in rotation["logs"] if log["name"] == "syslog")

    assert syslog["present"] is True
    assert syslog["current_bytes"] == 4_096
    assert syslog["rotated_bytes"] == 6 * 1_024
    assert syslog["policy_keep"] == 4
    excess_names = {"syslog.1.gz", "syslog.2.gz"}
    excess_files = [
        item
        for item in syslog["rotated_files"]
        if Path(item["path"]).name in excess_names
    ]
    expected_excess = sum(item["allocated_bytes"] for item in excess_files)
    assert len(syslog["policy_excess_files"]) == 2
    assert {Path(path).name for path in syslog["policy_excess_files"]} == excess_names
    assert syslog["policy_excess_bytes"] == expected_excess
    assert syslog["reclaimable_estimate_bytes"] == expected_excess
    assert syslog["estimate_basis"] == "logrotate:rotate-excess"
    journal_excess = max(
        0, rotation["journal_usage"]["allocated_bytes"] - 4 * 1024
    )
    assert rotation["journal_reclaimable_estimate_bytes"] == journal_excess
    assert rotation["data_mutations"] == 0


def test_cleanup_candidates_are_exact_and_require_approval(tmp_path):
    root = _fake_root(tmp_path)
    attribution = attribute_root_usage(
        root, filesystem={"used_bytes": 10_000_000, "total_bytes": 20_000_000}
    )
    rotation = inspect_syslog_rotation(root)
    candidates = plan_cleanup_candidates(attribution, rotation, min_unattributed_bytes=1)

    by_id = {candidate["id"]: candidate for candidate in candidates}
    prune = by_id["logrotate-prune-syslog"]
    assert {Path(path).name for path in prune["paths"]} == {
        "syslog.1.gz",
        "syslog.2.gz",
    }
    assert len(prune["paths"]) == 2
    assert prune["executed"] is False
    assert prune["requires_approval"] is True

    truncate = by_id["log-truncate-syslog"]
    assert truncate["paths"] == [str(root / "var/log/syslog")]
    assert truncate["requires_service_change"] is True

    journal = by_id["journald-vacuum"]
    expected_journal_excess = max(
        0, rotation["journal_usage"]["allocated_bytes"] - 4 * 1024
    )
    assert journal["reclaimable_estimate_bytes"] == expected_journal_excess

    audit = by_id["root-unattributed-audit"]
    assert audit["destructive"] is False
    assert audit["attributed_bytes"] == attribution["unattributed_bytes"]
    assert all(candidate["executed"] is False for candidate in candidates)
    assert all(candidate["requires_approval"] is True for candidate in candidates)


def test_collect_does_not_mutate_files(tmp_path):
    root = _fake_root(tmp_path)

    def snapshot():
        return {
            str(path.relative_to(root)): path.read_bytes()
            for path in sorted(root.rglob("*"))
            if path.is_file()
        }

    before = snapshot()
    report = collect_root_attribution(root, deadline_seconds=5, min_unattributed_bytes=1)
    assert snapshot() == before
    assert report["data_mutations"] == 0
    assert report["attribution"]["data_mutations"] == 0
    assert report["rotation"]["data_mutations"] == 0
    assert report["cleanup_candidates"]


def test_invalid_root_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        attribute_root_usage(tmp_path / "missing")
