import json

import pytest
from click.testing import CliRunner

from fixos.cli import anomalies_cmd


def _unexpected_scan(*args, **kwargs):
    pytest.fail("process-only diagnostics entered an unrequested scan")


def test_process_only_json_skips_disk_scans(monkeypatch):
    finding = {"category": "zombie-processes", "evidence": {"parent_pid": 123, "count": 17}}
    monkeypatch.setattr(anomalies_cmd, "scan_all", _unexpected_scan)
    monkeypatch.setattr(anomalies_cmd, "scan_processes", lambda: [finding])

    result = CliRunner().invoke(anomalies_cmd.anomalies, ["--processes-only", "--json"])

    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["schema"] == "fixos.host-anomalies/v1"
    assert report["scan_scope"] == "processes"
    assert report["findings"] == [finding]
    assert report["reclaimable_bytes"] == 0


@pytest.mark.parametrize("removal", [["--remove-safe"], ["--remove", "/tmp/example"]])
def test_process_only_rejects_removal_before_scanning(monkeypatch, removal):
    monkeypatch.setattr(anomalies_cmd, "scan_all", _unexpected_scan)
    monkeypatch.setattr(anomalies_cmd, "scan_processes", _unexpected_scan)

    result = CliRunner().invoke(anomalies_cmd.anomalies, ["--processes-only", *removal])

    assert result.exit_code == 2
    assert "--processes-only" in result.output


def _task(proc, pid, comm, state, wchan=None):
    entry = proc / str(pid)
    entry.mkdir(parents=True)
    (entry / "stat").write_text(f"{pid} ({comm}) {state} 1 1 1 0 -1\n")
    if wchan is not None:
        (entry / "wchan").write_text(wchan)


def test_summary_separates_d_waits_from_zombies(tmp_path):
    from fixos.diagnostics.process_states import summarize_process_states

    _task(tmp_path, 10, "kworker/u8:1 (flush)", "D", "inode_switch_wbs")
    _task(tmp_path, 11, "kworker", "D", "inode_switch_wbs")
    _task(tmp_path, 12, "rsync", "D")
    _task(tmp_path, 13, "defunct", "Z")
    _task(tmp_path, 14, "sleeper", "S")
    (tmp_path / "self").mkdir()
    (tmp_path / "99").mkdir()  # no stat file: unreadable, never counted

    summary = summarize_process_states(tmp_path)

    assert summary["available"] is True
    assert summary["total_tasks"] == 5
    assert summary["unreadable_tasks"] == 1
    assert summary["by_state"] == {"D": 3, "S": 1, "Z": 1}
    assert summary["uninterruptible_d_count"] == 3
    assert summary["zombie_count"] == 1
    assert summary["uninterruptible_by_wchan"] == {"inode_switch_wbs": 2, "unknown": 1}
    top = summary["uninterruptible_groups"][0]
    assert top["comm"] in {"kworker/u8:1 (flush)", "kworker"}
    assert {g["wchan"] for g in summary["uninterruptible_groups"]} == {"inode_switch_wbs", "unknown"}
    assert summary["uninterruptible_groups"][-1]["sample_pids"] == [12]


def test_summary_without_proc_is_unavailable_not_zero(tmp_path):
    from fixos.diagnostics.process_states import summarize_process_states

    summary = summarize_process_states(tmp_path / "missing")

    assert summary["available"] is False
    assert summary["total_tasks"] == 0
    assert summary["by_state"] == {}


def _states(**overrides):
    base = {
        "schema": "fixos.process-states/v1",
        "available": True,
        "total_tasks": 7,
        "unreadable_tasks": 0,
        "by_state": {"D": 4, "Z": 2, "S": 1},
        "uninterruptible_d_count": 4,
        "zombie_count": 2,
        "uninterruptible_by_wchan": {"inode_switch_wbs": 4},
        "uninterruptible_groups": [
            {"comm": "kworker", "wchan": "inode_switch_wbs", "count": 4, "sample_pids": [1, 2]}
        ],
    }
    base.update(overrides)
    return base


def test_process_only_json_includes_states_without_disk_scan(monkeypatch):
    monkeypatch.setattr(anomalies_cmd, "scan_all", _unexpected_scan)
    monkeypatch.setattr(anomalies_cmd, "scan_processes", list)
    monkeypatch.setattr(anomalies_cmd, "summarize_process_states", lambda: _states())

    result = CliRunner().invoke(anomalies_cmd.anomalies, ["--processes-only", "--json"])

    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["process_states"] == _states()
    assert report["findings"] == []
    assert report["reclaimable_bytes"] == 0


def test_process_only_text_reports_d_and_zombie_counts(monkeypatch):
    monkeypatch.setattr(anomalies_cmd, "scan_processes", list)
    monkeypatch.setattr(anomalies_cmd, "summarize_process_states", lambda: _states())

    result = CliRunner().invoke(anomalies_cmd.anomalies, ["--processes-only"])

    assert result.exit_code == 0, result.output
    assert "4 w oczekiwaniu" in result.output
    assert "2 zombie" in result.output
    assert "kworker @ inode_switch_wbs" in result.output


def test_full_scan_report_is_unchanged(monkeypatch):
    report = {"schema": "fixos.host-anomalies/v1", "findings": [], "reclaimable_bytes": 0}
    monkeypatch.setattr(anomalies_cmd, "scan_all", lambda **kwargs: dict(report))
    monkeypatch.setattr(
        anomalies_cmd, "summarize_process_states", lambda: pytest.fail("not requested")
    )

    result = CliRunner().invoke(anomalies_cmd.anomalies, ["--json"])

    assert result.exit_code == 0, result.output
    assert "process_states" not in json.loads(result.output)
