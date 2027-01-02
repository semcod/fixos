from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from fixos.diagnostics import quick_snapshot


def _resources(*, disk_used=500, memory_used=300, cpu=10):
    return {
        "cpu": {
            "percent": cpu,
            "logical_cpus": 4,
            "load": [0.2, 0.2, 0.2],
            "load_1_normalized_percent": 5,
        },
        "memory": {
            "total_bytes": 1000,
            "used_bytes": memory_used,
            "available_bytes": 1000 - memory_used,
            "percent": memory_used / 10,
        },
        "swap": {"total_bytes": 1000, "used_bytes": 100, "percent": 10},
        "disk": {
            "mount": "/",
            "total_bytes": 10 * 1024**3,
            "used_bytes": disk_used,
            "free_bytes": 10 * 1024**3 - disk_used,
            "percent": 50,
        },
        "top_processes": [],
    }


def _cache_item(size):
    return {
        "id": "pip",
        "label": "pip cache",
        "size_bytes": size,
        "size_gb": size / 1024**3,
        "paths": ["/tmp/home/.cache/pip"],
        "command": "python -m pip cache purge",
        "risk": "safe",
        "complete": True,
    }


def test_first_snapshot_creates_baseline_then_reports_growth(monkeypatch, tmp_path):
    first_resources = _resources(disk_used=4 * 1024**3, memory_used=300)
    second_resources = _resources(
        disk_used=6 * 1024**3,
        memory_used=500,
    )
    resources = iter((first_resources, second_resources))
    caches = iter(
        (
            ([_cache_item(1 * 1024**3)], [], True),
            ([_cache_item(2 * 1024**3)], [], True),
        )
    )
    monkeypatch.setattr(quick_snapshot, "_resource_snapshot", lambda: next(resources))
    monkeypatch.setattr(
        quick_snapshot,
        "_measure_caches",
        lambda home, timeout: next(caches),
    )
    monkeypatch.setattr(quick_snapshot, "_cached_docker_review", lambda now, **_: None)
    monkeypatch.setattr(
        quick_snapshot,
        "_detect_context",
        lambda cwd: {
            "os": "Linux",
            "distribution": "Test Linux",
            "profile": "developer",
            "tech_stack": ["python"],
        },
    )

    started = datetime(2026, 7, 23, 8, tzinfo=timezone.utc)
    first = quick_snapshot.collect_quick_snapshot(
        state_dir=tmp_path,
        home=tmp_path,
        cwd=tmp_path,
        now=started,
    )
    second = quick_snapshot.collect_quick_snapshot(
        state_dir=tmp_path,
        home=tmp_path,
        cwd=tmp_path,
        now=started + timedelta(hours=1),
    )

    assert first["growth"]["status"] == "baseline_created"
    assert second["growth"]["status"] == "compared"
    assert second["growth"]["disk_delta_bytes"] == 2 * 1024**3
    assert second["growth"]["cache_growth"] == [{"id": "pip", "delta_bytes": 1024**3}]
    assert second["growth"]["today"]["disk_delta_bytes"] == 2 * 1024**3
    assert second["growth"]["escalating"][0]["resource"] == "disk"
    assert (tmp_path / "quick-history.json").exists()


def test_no_save_does_not_create_history(monkeypatch, tmp_path):
    monkeypatch.setattr(
        quick_snapshot, "_resource_snapshot", lambda: deepcopy(_resources())
    )
    monkeypatch.setattr(
        quick_snapshot, "_measure_caches", lambda home, timeout: ([], [], True)
    )
    monkeypatch.setattr(quick_snapshot, "_cached_docker_review", lambda now, **_: None)
    monkeypatch.setattr(quick_snapshot, "_detect_context", lambda cwd: {})

    result = quick_snapshot.collect_quick_snapshot(
        state_dir=tmp_path,
        home=tmp_path,
        cwd=tmp_path,
        save=False,
    )

    assert result["growth"]["status"] == "baseline_created"
    assert not (tmp_path / "quick-history.json").exists()


def test_safe_cache_rules_never_scan_broad_or_user_data_paths():
    all_paths = {
        path
        for rule in quick_snapshot.CACHE_RULES
        if rule.risk == "safe"
        for path in rule.paths
    }

    assert "/" not in all_paths
    assert "~" not in all_paths
    assert not any("models" in path.lower() for path in all_paths)
    assert not any("extensions" in path.lower() for path in all_paths)
    assert not any("Trash" in path for path in all_paths)


def test_compiler_cache_rule_covers_ccache_and_sccache():
    rule = next(rule for rule in quick_snapshot.CACHE_RULES if rule.id == "ccache")

    assert "ccache --clear" in rule.command
    assert "~/.cache/sccache/*" in rule.command


def test_fresh_cached_docker_data_is_review_only(monkeypatch, tmp_path):
    cache_root = tmp_path / "cache"
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache_root))
    path = cache_root / "fixos" / "docker-usage.json"
    path.parent.mkdir(parents=True)
    now = datetime.now().astimezone()
    path.write_text(
        (
            '{"generated_at":"' + now.isoformat() + '","usage":{"rows":{"Build Cache":'
            '{"reclaimable_mb":2048}}}}'
        ),
        encoding="utf-8",
    )

    item = quick_snapshot._cached_docker_review(now)

    assert item is not None
    assert item["risk"] == "review"
    assert item["size_gb"] == 2


def test_developer_profile_uses_its_disk_threshold():
    resources = _resources()
    resources["disk"]["percent"] = 80
    thresholds = quick_snapshot._profile_thresholds("developer")

    alerts = quick_snapshot._alerts(
        resources,
        {"escalating": []},
        thresholds,
    )

    assert thresholds["disk_usage_warning"] == 75
    assert alerts[0]["resource"] == "disk"


def test_process_load_is_sampled_and_ranked_by_cpu_or_memory(monkeypatch):
    class FakeProcess:
        def __init__(self, pid, name, memory_percent, sampled_cpu):
            self.info = {
                "pid": pid,
                "name": name,
                "memory_percent": memory_percent,
            }
            self.sampled_cpu = sampled_cpu
            self.calls = 0

        def cpu_percent(self, interval=None):
            self.calls += 1
            return 0 if self.calls == 1 else self.sampled_cpu

    memory_hog = FakeProcess(101, "memory-hog", 30, 0)
    cpu_hog = FakeProcess(202, "cpu-hog", 20, 400)
    idle = FakeProcess(303, "idle", 1, 0)
    processes = [memory_hog, cpu_hog, idle]
    monkeypatch.setattr(quick_snapshot.psutil, "process_iter", lambda attrs: processes)
    monkeypatch.setattr(quick_snapshot.psutil, "cpu_percent", lambda interval: 42.5)

    system_cpu, top = quick_snapshot._sample_process_load(8, interval=0)

    assert system_cpu == 42.5
    assert [item["pid"] for item in top] == [202, 101, 303]
    assert top[0]["cpu_percent"] == 400
    assert all(process.calls == 2 for process in processes)


def test_measure_caches_uses_native_batch_measurement(tmp_path, monkeypatch):
    cache_dir = tmp_path / ".cache" / "pip"
    cache_dir.mkdir(parents=True)
    (cache_dir / "sample.whl").write_bytes(b"0" * 2048)

    from unittest.mock import MagicMock
    mock_batch = MagicMock(return_value={str(cache_dir): {"bytes": 2048}})
    monkeypatch.setattr("fixos.diagnostics.native_scan.measure_batch", mock_batch)

    safe, _review, _complete = quick_snapshot._measure_caches(tmp_path)
    mock_batch.assert_called_once()
    pip_item = next((item for item in safe if item["id"] == "pip"), None)
    assert pip_item is not None
    assert pip_item["size_bytes"] == 2048


def test_measure_caches_falls_back_when_native_batch_fails(tmp_path, monkeypatch):
    cache_dir = tmp_path / ".cache" / "pip"
    cache_dir.mkdir(parents=True)

    from unittest.mock import MagicMock
    monkeypatch.setattr("fixos.diagnostics.native_scan.measure_batch", MagicMock(side_effect=OSError("binary unavailable")))
    monkeypatch.setattr(quick_snapshot, "_du_kib", MagicMock(return_value=(1024, None)))

    safe, _review, _complete = quick_snapshot._measure_caches(tmp_path)
    pip_item = next((item for item in safe if item["id"] == "pip"), None)
    assert pip_item is not None
    assert pip_item["size_bytes"] == 1024 * 1024



def test_measure_caches_bounds_native_batch(tmp_path, monkeypatch):
    (tmp_path / ".cache" / "pip").mkdir(parents=True)
    from unittest.mock import MagicMock

    mock_batch = MagicMock(return_value={})
    monkeypatch.setattr("fixos.diagnostics.native_scan.measure_batch", mock_batch)
    monkeypatch.setattr(quick_snapshot, "_du_kib", MagicMock(return_value=(None, "timeout")))

    quick_snapshot._measure_caches(tmp_path, timeout=1.5)

    kwargs = mock_batch.call_args.kwargs
    assert kwargs["timeout"] == 3.0
    assert kwargs["python_fallback"] is False


def test_measure_caches_propagates_native_batch_errors_to_completeness(
    tmp_path, monkeypatch
):
    cache_dir = tmp_path / ".cache" / "pip"
    cache_dir.mkdir(parents=True)
    from unittest.mock import MagicMock

    mock_batch = MagicMock(
        return_value={
            str(cache_dir.resolve()): {
                "bytes": 4096,
                "errors": [f"{cache_dir}/secret: Permission denied"],
                "complete": False,
            }
        }
    )
    monkeypatch.setattr("fixos.diagnostics.native_scan.measure_batch", mock_batch)

    safe, _review, complete = quick_snapshot._measure_caches(tmp_path)
    pip_item = next(item for item in safe if item["id"] == "pip")
    assert complete is False
    assert pip_item["complete"] is False
    assert pip_item["measurement_errors"] == [f"{cache_dir}/secret: Permission denied"]


def test_measure_caches_falls_back_to_du_for_paths_omitted_by_partial_native_batch(
    tmp_path, monkeypatch
):
    pip_dir = tmp_path / ".cache" / "pip"
    uv_dir = tmp_path / ".cache" / "uv"
    pip_dir.mkdir(parents=True)
    uv_dir.mkdir(parents=True)
    from unittest.mock import MagicMock

    mock_batch = MagicMock(
        return_value={
            str(pip_dir.resolve()): {"bytes": 2048, "errors": [], "complete": True}
        }
    )
    du_mock = MagicMock(return_value=(512, None))
    monkeypatch.setattr("fixos.diagnostics.native_scan.measure_batch", mock_batch)
    monkeypatch.setattr(quick_snapshot, "_du_kib", du_mock)

    safe, _review, complete = quick_snapshot._measure_caches(tmp_path)
    items = {item["id"]: item for item in safe}
    assert complete is True
    assert items["pip"]["size_bytes"] == 2048
    assert items["uv"]["size_bytes"] == 512 * 1024
    du_called_paths = {call.args[0] for call in du_mock.call_args_list}
    assert uv_dir in du_called_paths
    assert pip_dir not in du_called_paths


def test_timed_out_cache_shows_last_complete_size():
    items = [
        {"id": "uv", "size_bytes": 0, "size_gb": 0.0, "complete": False},
        {"id": "pip", "size_bytes": 10, "size_gb": 0.0, "complete": True},
    ]
    history = [
        {"generated_at": "t1", "cache_sizes": {"uv": 5 * 1024**3}, "cache_complete": {"uv": True}},
        {"generated_at": "t2", "cache_sizes": {"uv": 1}, "cache_complete": {"uv": False}},
    ]

    quick_snapshot._fill_from_history(items, history)

    assert items[0]["size_bytes"] == 5 * 1024**3
    assert items[0]["last_complete_at"] == "t1"
    assert items[0]["complete"] is False
    assert "last_complete_at" not in items[1]


def test_disk_critical_alert_downgrades_to_warning_on_multi_tb_filesystem():
    resources = _resources()
    total_bytes = 2 * 1024**4  # 2 TiB
    free_bytes = 100 * 1024**3  # 100 GiB (>= 50 GiB threshold)
    resources["disk"] = {
        "mount": "/",
        "total_bytes": total_bytes,
        "used_bytes": total_bytes - free_bytes,
        "free_bytes": free_bytes,
        "percent": 95.1,
    }
    thresholds = quick_snapshot._profile_thresholds("developer")

    alerts = quick_snapshot._alerts(
        resources,
        {"escalating": []},
        thresholds,
    )

    disk_alerts = [a for a in alerts if a["resource"] == "disk"]
    assert len(disk_alerts) == 1
    alert = disk_alerts[0]
    assert alert["severity"] == "warning"
    assert "100.0 GB" in alert["message"]
    assert "Dysk systemowy przekroczył próg krytyczny" in alert["message"]


def test_disk_critical_alert_remains_critical_on_small_filesystem():
    resources = _resources()
    total_bytes = 100 * 1024**3  # 100 GiB
    free_bytes = 4 * 1024**3  # 4 GiB (< 50 GiB threshold)
    resources["disk"] = {
        "mount": "/",
        "total_bytes": total_bytes,
        "used_bytes": total_bytes - free_bytes,
        "free_bytes": free_bytes,
        "percent": 96.0,
    }
    thresholds = quick_snapshot._profile_thresholds("developer")

    alerts = quick_snapshot._alerts(
        resources,
        {"escalating": []},
        thresholds,
    )

    disk_alerts = [a for a in alerts if a["resource"] == "disk"]
    assert len(disk_alerts) == 1
    alert = disk_alerts[0]
    assert alert["severity"] == "critical"
    assert alert["message"] == "Dysk systemowy przekroczył próg krytyczny 95%."


def test_disk_critical_alert_safe_free_space_boundary():
    thresholds = {
        "disk_usage_critical": 95,
        "disk_usage_warning": 85,
        "memory_usage_warning": 80,
        "memory_usage_critical": 90,
        "swap_usage_warning": 75,
        "cpu_usage_warning": 90,
    }

    # Exactly 50 GiB free -> downgraded to warning
    resources_at_boundary = _resources()
    resources_at_boundary["disk"] = {
        "mount": "/",
        "total_bytes": 1000 * 1024**3,
        "used_bytes": 950 * 1024**3,
        "free_bytes": 50 * 1024**3,
        "percent": 95.0,
    }
    alerts_at = quick_snapshot._alerts(
        resources_at_boundary, {"escalating": []}, thresholds
    )
    disk_at = next(a for a in alerts_at if a["resource"] == "disk")
    assert disk_at["severity"] == "warning"
    assert "50.0 GB" in disk_at["message"]

    # Just below 50 GiB free -> critical
    resources_below = _resources()
    resources_below["disk"] = {
        "mount": "/",
        "total_bytes": 1000 * 1024**3,
        "used_bytes": 950 * 1024**3 + 1,
        "free_bytes": 50 * 1024**3 - 1,
        "percent": 95.0,
    }
    alerts_below = quick_snapshot._alerts(
        resources_below, {"escalating": []}, thresholds
    )
    disk_below = next(a for a in alerts_below if a["resource"] == "disk")
    assert disk_below["severity"] == "critical"


def test_disk_critical_alert_on_multi_tb_filesystem_when_nearly_exhausted():
    resources = _resources()
    total_bytes = 4 * 1024**4  # 4 TiB
    free_bytes = 20 * 1024**3  # 20 GiB (< 50 GiB threshold)
    resources["disk"] = {
        "mount": "/",
        "total_bytes": total_bytes,
        "used_bytes": total_bytes - free_bytes,
        "free_bytes": free_bytes,
        "percent": 99.5,
    }
    thresholds = quick_snapshot._profile_thresholds("developer")

    alerts = quick_snapshot._alerts(
        resources,
        {"escalating": []},
        thresholds,
    )

    disk_alerts = [a for a in alerts if a["resource"] == "disk"]
    assert len(disk_alerts) == 1
    assert disk_alerts[0]["severity"] == "critical"



def test_over_commit_is_a_critical_freeze_risk():
    resources = _resources()
    resources["commit"] = {
        "percent": 179.0,
        "limit_bytes": 10 * 1024**3,
        "committed_bytes": 18 * 1024**3,
    }
    alerts = quick_snapshot._alerts(
        resources, {"escalating": []}, quick_snapshot._profile_thresholds("developer")
    )
    commit_alerts = [a for a in alerts if a["resource"] == "commit"]
    assert len(commit_alerts) == 1
    assert commit_alerts[0]["severity"] == "critical"
    assert "179%" in commit_alerts[0]["message"]


def test_commit_above_warning_is_not_yet_critical():
    resources = _resources()
    resources["commit"] = {"percent": 95.0, "limit_bytes": 10, "committed_bytes": 9}
    alerts = quick_snapshot._alerts(
        resources, {"escalating": []}, quick_snapshot._profile_thresholds("developer")
    )
    commit_alerts = [a for a in alerts if a["resource"] == "commit"]
    assert [a["severity"] for a in commit_alerts] == ["warning"]


def test_over_commit_under_heuristic_overcommit_without_pressure_is_warning():
    resources = _resources()
    resources["commit"] = {
        "percent": 226.0,
        "limit_bytes": 10 * 1024**3,
        "committed_bytes": 22 * 1024**3,
        "overcommit_mode": 0,
    }
    resources["pressure"] = {"memory_full_avg10": 0.18, "memory_some_avg10": 0.2}
    alerts = quick_snapshot._alerts(
        resources, {"escalating": []}, quick_snapshot._profile_thresholds("developer")
    )
    commit_alerts = [a for a in alerts if a["resource"] == "commit"]
    assert len(commit_alerts) == 1
    assert commit_alerts[0]["severity"] == "warning"
    assert "overcommit_mode=0" in commit_alerts[0]["message"]


def test_over_commit_under_heuristic_overcommit_with_psi_is_critical():
    resources = _resources()
    resources["commit"] = {
        "percent": 226.0,
        "limit_bytes": 10 * 1024**3,
        "committed_bytes": 22 * 1024**3,
        "overcommit_mode": 0,
    }
    resources["pressure"] = {"memory_full_avg10": 12.0, "memory_some_avg10": 20.0}
    alerts = quick_snapshot._alerts(
        resources, {"escalating": []}, quick_snapshot._profile_thresholds("developer")
    )
    commit_alerts = [a for a in alerts if a["resource"] == "commit"]
    assert [a["severity"] for a in commit_alerts] == ["critical"]


def test_over_commit_under_strict_overcommit_is_critical():
    resources = _resources()
    resources["commit"] = {
        "percent": 179.0,
        "limit_bytes": 10 * 1024**3,
        "committed_bytes": 18 * 1024**3,
        "overcommit_mode": 2,
    }
    alerts = quick_snapshot._alerts(
        resources, {"escalating": []}, quick_snapshot._profile_thresholds("developer")
    )
    commit_alerts = [a for a in alerts if a["resource"] == "commit"]
    assert [a["severity"] for a in commit_alerts] == ["critical"]


def test_read_commit_reports_overcommit_mode(monkeypatch, tmp_path):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("CommitLimit: 1000 kB\nCommitted_AS: 2000 kB\n", encoding="ascii")
    overcommit = tmp_path / "overcommit_memory"
    overcommit.write_text("0\n", encoding="ascii")
    monkeypatch.setattr(quick_snapshot, "MEMINFO_PATH", meminfo)
    monkeypatch.setattr(quick_snapshot, "OVERCOMMIT_PATH", overcommit)

    commit = quick_snapshot._read_commit(10, 10)

    assert commit["percent"] == 200.0
    assert commit["overcommit_mode"] == 0


def test_memory_pressure_full_is_critical_above_ten_percent():
    resources = _resources()
    resources["pressure"] = {
        "memory_full_avg10": 62.0,
        "memory_some_avg10": 70.0,
        "io_full_avg10": 1.0,
    }
    alerts = quick_snapshot._alerts(
        resources, {"escalating": []}, quick_snapshot._profile_thresholds("developer")
    )
    pressure_alerts = [a for a in alerts if a["resource"] == "pressure"]
    assert len(pressure_alerts) == 1
    assert pressure_alerts[0]["severity"] == "critical"


def test_unmeasured_commit_and_pressure_do_not_invent_alerts():
    alerts = quick_snapshot._alerts(
        _resources(), {"escalating": []}, quick_snapshot._profile_thresholds("developer")
    )
    assert not [a for a in alerts if a["resource"] in {"commit", "pressure"}]


def test_resource_snapshot_reports_commit_and_pressure_keys(monkeypatch):
    monkeypatch.setattr(quick_snapshot, "_read_commit", lambda total, swap: {"percent": 120.0})
    monkeypatch.setattr(quick_snapshot, "_read_pressure_avg10", lambda resource, kind="full": 12.0)
    resources = quick_snapshot._resource_snapshot()
    assert resources["commit"]["percent"] == 120.0
    assert resources["pressure"]["memory_full_avg10"] == 12.0


def _inode_alerts(percent, path="/tmp"):
    resources = _resources()
    resources["inodes"] = [
        {"path": path, "total": 1000, "used": 10 * percent, "free": 1000 - 10 * percent, "percent": percent}
    ]
    alerts = quick_snapshot._alerts(
        resources, {"escalating": []}, quick_snapshot._profile_thresholds("developer")
    )
    return [a for a in alerts if a["resource"] == "inodes"]


def test_inode_alert_levels(monkeypatch):
    monkeypatch.setattr(quick_snapshot.tempfile, "gettempdir", lambda: "/tmp")
    assert _inode_alerts(74) == []
    (warning,) = _inode_alerts(82)
    assert warning["severity"] == "warning"
    assert "82%" in warning["message"] and "zostało 180" in warning["message"]
    assert "fixos cleanup --tmp --list" in warning["message"]
    assert _inode_alerts(95)[0]["severity"] == "critical"
    assert "fixos cleanup" not in _inode_alerts(82, path="/")[0]["message"]


def test_inode_usage_reports_each_limited_filesystem_once(monkeypatch):
    devices = {"/": 1, "/tmp": 2, "/tmp/same": 2, "/btrfs": 3}
    limits = {"/": (100, 40), "/tmp": (1000, 180), "/tmp/same": (1000, 180), "/btrfs": (0, 0)}

    def stat(path):
        if path not in devices:
            raise FileNotFoundError(path)
        return SimpleNamespace(st_dev=devices[path])

    def statvfs(path):
        total, free = limits[path]
        return SimpleNamespace(f_files=total, f_ffree=free, f_favail=free)

    fake_os = SimpleNamespace(stat=stat, statvfs=statvfs)
    monkeypatch.setattr(quick_snapshot, "os", fake_os)
    rows = quick_snapshot._inode_usage(("/", "/tmp", "/tmp/same", "/btrfs", "/missing"))
    assert [(row["path"], row["percent"], row["free"]) for row in rows] == [
        ("/", 60.0, 40),
        ("/tmp", 82.0, 180),
    ]


def test_quick_summary_shows_inode_use(capsys):
    from fixos.cli.quick_cmd import render_quick_snapshot

    snapshot = {
        "resources": _resources() | {"inodes": [{"path": "/tmp", "percent": 82.0}]},
        "context": {"tech_stack": [], "distribution": "Linux", "profile": "developer"},
        "safe_reclaim": {"measurement_complete": True, "estimated_max_bytes": 0, "items": []},
        "review": [],
        "growth": {"status": "baseline_created", "message": ""},
        "alerts": [],
        "duration_ms": 1,
    }
    render_quick_snapshot(snapshot, compact=True)
    assert "pliki /tmp 82%" in capsys.readouterr().out


def test_inode_pressure_recommends_sub_24h_tmp_retention(monkeypatch):
    monkeypatch.setattr(quick_snapshot.tempfile, "gettempdir", lambda: "/tmp")
    warning = _inode_alerts(86)[0]
    assert "--retention 6h" in warning["message"]
    assert "Sprawdź przyczynę: fixos flow run storage" in warning["message"]
    critical = _inode_alerts(96)[0]
    assert critical["severity"] == "critical"
    assert "--retention 2h" in critical["message"]
    assert "Sprawdź przyczynę: fixos flow run storage" in critical["message"]


def test_safe_tempdir_handles_zero_free_inodes(monkeypatch):
    import tempfile

    def fail_gettempdir():
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(tempfile, "gettempdir", fail_gettempdir)
    assert quick_snapshot._safe_tempdir() == "/tmp"


def test_swap_absolute_gib_alert_even_below_percentage_threshold(monkeypatch):
    monkeypatch.setattr(quick_snapshot.tempfile, "gettempdir", lambda: "/tmp")
    resources = _resources()
    gib = 1024**3
    resources["swap"] = {"total_bytes": 55 * gib, "used_bytes": 23 * gib, "percent": 42.0}
    alerts = quick_snapshot._alerts(
        resources, {"escalating": []}, quick_snapshot._profile_thresholds("developer")
    )
    swap_alerts = [a for a in alerts if a["resource"] == "swap"]
    assert len(swap_alerts) == 1
    assert swap_alerts[0]["severity"] == "critical"
    assert "23.0 GiB" in swap_alerts[0]["message"]
    assert "55.0 GiB" in swap_alerts[0]["message"]


def test_systemd_user_timer_storm_alert_reports_burst(monkeypatch):
    monkeypatch.setattr(quick_snapshot.tempfile, "gettempdir", lambda: "/tmp")
    resources = _resources()
    resources["systemd_user_timers"] = {
        "available": True,
        "total": 150,
        "recent_5m": 94,
        "due_within_5m": 12,
    }
    alerts = quick_snapshot._alerts(
        resources, {"escalating": []}, quick_snapshot._profile_thresholds("developer")
    )
    timer_alerts = [a for a in alerts if a["resource"] == "systemd-timers"]
    assert len(timer_alerts) == 1
    assert timer_alerts[0]["severity"] == "critical"
    assert "150" in timer_alerts[0]["message"]
    assert "94" in timer_alerts[0]["message"]
    assert "systemctl --user list-timers --all" in timer_alerts[0]["message"]

    resources["systemd_user_timers"] = {
        "available": True,
        "total": 10,
        "recent_5m": 2,
        "due_within_5m": 3,
    }
    alerts = quick_snapshot._alerts(
        resources, {"escalating": []}, quick_snapshot._profile_thresholds("developer")
    )
    assert not [a for a in alerts if a["resource"] == "systemd-timers"]


def test_zombie_alert_scales_with_total_process_count(monkeypatch):
    monkeypatch.setattr(quick_snapshot.tempfile, "gettempdir", lambda: "/tmp")
    thresholds = quick_snapshot._profile_thresholds("developer")

    resources = _resources()
    resources["process_states"] = {"complete": True, "total": 1500, "zombies": 9}
    alerts = quick_snapshot._alerts(resources, {"escalating": []}, thresholds)
    assert not [a for a in alerts if a["resource"] == "zombies"]

    resources["process_states"] = {"complete": True, "total": 100, "zombies": 9}
    alerts = quick_snapshot._alerts(resources, {"escalating": []}, thresholds)
    zombie_alerts = [a for a in alerts if a["resource"] == "zombies"]
    assert len(zombie_alerts) == 1
    assert zombie_alerts[0]["severity"] == "warning"
    assert "9" in zombie_alerts[0]["message"] and "100" in zombie_alerts[0]["message"]


def test_systemd_user_timers_counts_recent_and_due_windows(monkeypatch):
    now_us = int(quick_snapshot.time.time() * 1_000_000)
    payload = [
        {"unit": "a.timer", "last": now_us - 60_000_000, "next": now_us + 120_000_000},
        {"unit": "b.timer", "last": now_us - 600_000_000, "next": now_us + 600_000_000},
        {"unit": "c.timer", "last": 0, "next": 0},
    ]
    class Done:
        returncode = 0
        stdout = quick_snapshot.json.dumps(payload)
        stderr = ""

    monkeypatch.setattr(quick_snapshot.subprocess, "run", lambda *a, **k: Done())
    timers = quick_snapshot._systemd_user_timers()
    assert timers == {
        "available": True,
        "total": 3,
        "recent_5m": 1,
        "due_within_5m": 1,
        "error": None,
    }
