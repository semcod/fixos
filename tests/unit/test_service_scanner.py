"""Testy jednostkowe dla ServiceDataScanner."""

from __future__ import annotations

import subprocess
from pathlib import Path

from fixos.diagnostics.service_cleanup import ServiceCleaner
from fixos.diagnostics.service_scanner import (
    ServiceDataInfo,
    ServiceDataScanner,
    ServiceType,
)


def _home_path(*parts: str) -> str:
    return str(Path.home().joinpath(*parts))


def test_zero_threshold_includes_a_small_cache(tmp_path, monkeypatch):
    cache = tmp_path / "pip"
    cache.mkdir()
    (cache / "wheel").write_bytes(b"x" * 4096)
    monkeypatch.setitem(ServiceDataScanner.SERVICE_PATHS, ServiceType.PIP, [str(cache)])

    assert ServiceDataScanner().scan_service(ServiceType.PIP) == []
    entries = ServiceDataScanner(threshold_mb=0).scan_service(ServiceType.PIP)
    assert [entry.path for entry in entries] == [str(cache)]


class TestChromeSafetyClassification:
    def test_chrome_profile_is_marked_for_review(self, monkeypatch):
        scanner = ServiceDataScanner(threshold_mb=1)
        profile_path = _home_path(".config", "google-chrome")

        monkeypatch.setattr(scanner, "_get_path_size_mb", lambda path: 537.0)
        monkeypatch.setattr(
            scanner._details_provider, "get_details", lambda service_type, path: {}
        )

        info = scanner._analyze_service_path(ServiceType.CHROME, profile_path)

        assert info is not None
        assert info.safe_to_cleanup is False
        assert profile_path in info.cleanup_command

    def test_chrome_cache_path_is_marked_safe(self, monkeypatch):
        scanner = ServiceDataScanner(threshold_mb=1)
        cache_path = _home_path(".cache", "google-chrome")

        monkeypatch.setattr(scanner, "_get_path_size_mb", lambda path: 40.0)
        monkeypatch.setattr(
            scanner._details_provider, "get_details", lambda service_type, path: {}
        )

        info = scanner._analyze_service_path(ServiceType.CHROME, cache_path)

        assert info is not None
        assert info.safe_to_cleanup is True
        assert cache_path in info.cleanup_command


class TestServiceMerge:
    def test_scan_service_merges_multiple_paths(self, monkeypatch):
        scanner = ServiceDataScanner(threshold_mb=1)
        cursor_cache = _home_path(".config", "Cursor", "Cache")
        cursor_extensions = _home_path(".cursor", "extensions")

        def fake_analyze(service_type, path):
            sizes = {
                cursor_cache: 16000.0,
                cursor_extensions: 800.0,
            }
            size_mb = sizes.get(path, 0.0)
            if size_mb <= 0:
                return None
            return ServiceDataInfo(
                service_type=service_type,
                name=service_type.value.title(),
                path=path,
                size_mb=size_mb,
                size_gb=round(size_mb / 1024, 3),
                description="Cursor editor cache",
                can_cleanup=True,
                cleanup_command="rm -rf cache",
                preview_command="du -sh",
                safe_to_cleanup=False,
            )

        monkeypatch.setattr(scanner, "_analyze_service_path", fake_analyze)
        monkeypatch.setattr(
            "fixos.diagnostics.service_scanner.glob.glob",
            lambda pattern: [pattern],
        )
        monkeypatch.setattr(
            "fixos.diagnostics.service_scanner.os.path.exists", lambda path: True
        )

        results = scanner.scan_service(ServiceType.CURSOR)

        assert len(results) == 1
        assert results[0].size_mb == 16800.0
        assert results[0].details["merged_count"] == 2
        assert len(results[0].details["paths"]) == 2


class TestRiskLevelClassification:
    """The 3-tier risk model: safe (rebuildable cache) / review (consider,
    e.g. reinstallable apps or unrecognized dirs) / dangerous (real
    installed application data, never auto-selected for bulk cleanup)."""

    def test_cursor_extensions_dir_is_dangerous_not_safe(self, monkeypatch):
        scanner = ServiceDataScanner(threshold_mb=1)
        path = _home_path(".cursor", "extensions")

        monkeypatch.setattr(scanner, "_get_path_size_mb", lambda p: 1200.0)
        monkeypatch.setattr(
            scanner._details_provider, "get_details", lambda service_type, path: {}
        )

        info = scanner._analyze_service_path(ServiceType.CURSOR, path)

        assert info is not None
        assert info.risk_level == "dangerous"
        assert info.safe_to_cleanup is False
        assert "Extensions" in info.name

    def test_cursor_cache_dir_is_safe(self, monkeypatch):
        scanner = ServiceDataScanner(threshold_mb=1)
        path = _home_path(".config", "Cursor", "Cache")

        monkeypatch.setattr(scanner, "_get_path_size_mb", lambda p: 900.0)
        monkeypatch.setattr(
            scanner._details_provider, "get_details", lambda service_type, path: {}
        )

        info = scanner._analyze_service_path(ServiceType.CURSOR, path)

        assert info is not None
        assert info.risk_level == "safe"
        assert info.safe_to_cleanup is True

    def test_vscode_extensions_dir_is_dangerous(self, monkeypatch):
        scanner = ServiceDataScanner(threshold_mb=1)
        path = _home_path(".vscode", "extensions")

        monkeypatch.setattr(scanner, "_get_path_size_mb", lambda p: 2000.0)
        monkeypatch.setattr(
            scanner._details_provider, "get_details", lambda service_type, path: {}
        )

        info = scanner._analyze_service_path(ServiceType.VSCODE, path)

        assert info.risk_level == "dangerous"
        assert info.can_cleanup is False
        assert info.cleanup_command == ""

    def test_scan_service_splits_cursor_cache_and_extensions(self, monkeypatch):
        """Real (non-mocked-classification) scan: the safe cache dirs and
        the dangerous extensions dir must land in separate entries, never
        merged into a single "safe" blob."""
        scanner = ServiceDataScanner(threshold_mb=1)
        sizes = {
            _home_path(".config", "Cursor", "Cache"): 900.0,
            _home_path(".config", "Cursor", "CachedData"): 100.0,
            _home_path(".cursor", "extensions"): 1200.0,
        }

        monkeypatch.setattr(scanner, "_get_path_size_mb", lambda p: sizes.get(p, 0.0))
        monkeypatch.setattr(
            scanner._details_provider, "get_details", lambda service_type, path: {}
        )
        monkeypatch.setattr(
            "fixos.diagnostics.service_scanner.glob.glob",
            lambda pattern: [pattern],
        )
        monkeypatch.setattr(
            "fixos.diagnostics.service_scanner.os.path.exists",
            lambda path: path in sizes,
        )

        results = scanner.scan_service(ServiceType.CURSOR)

        by_risk = {r.risk_level: r for r in results}
        assert set(by_risk) == {"safe", "dangerous"}
        assert by_risk["safe"].size_mb == 1000.0
        assert by_risk["dangerous"].size_mb == 1200.0
        assert by_risk["safe"].can_cleanup is True
        assert by_risk["dangerous"].can_cleanup is False
        assert by_risk["dangerous"].cleanup_command == ""


class TestDockerDaemonSizeFallback:
    """/var/lib/docker is normally root-only (mode 0710): `du` reports
    permission-denied and silently returns ~0, hiding potentially hundreds
    of GB of real Docker usage. `docker system df` asks the daemon instead,
    which works regardless of filesystem permissions."""

    def test_parse_human_size_to_mb(self):
        parse = ServiceDataScanner._parse_human_size_to_mb
        assert parse("158.3GB") == 158.3 * 1024
        assert parse("13.73GB") == 13.73 * 1024
        assert parse("245MB") == 245.0
        assert parse("0B") == 0.0
        assert parse("1.2TB") == 1.2 * 1024 * 1024
        assert parse("garbage") == 0.0

    def test_var_lib_docker_falls_back_to_daemon_size_when_du_reports_zero(
        self, monkeypatch
    ):
        scanner = ServiceDataScanner(threshold_mb=1)

        # Simulate `du` hitting "Permission denied" on the root-owned dir.
        monkeypatch.setattr(scanner, "_get_path_size_mb", lambda p: 0.0)
        monkeypatch.setattr(
            scanner,
            "_get_docker_daemon_size_mb",
            lambda: 158.3 * 1024 + 13.73 * 1024 + 103.2 * 1024 + 3.732 * 1024,
        )
        monkeypatch.setattr(
            scanner._details_provider, "get_details", lambda service_type, path: {}
        )

        info = scanner._analyze_service_path(ServiceType.DOCKER, "/var/lib/docker")

        assert info is not None
        assert info.size_gb > 270
        assert info.risk_level == "dangerous"

    def test_docker_daemon_size_unused_for_other_services(self, monkeypatch):
        """The daemon-size override is scoped to Docker's own root-owned
        path — it must not leak into unrelated scans."""
        scanner = ServiceDataScanner(threshold_mb=1)
        called = {"count": 0}

        def fake_daemon_size():
            called["count"] += 1
            return 999999.0

        monkeypatch.setattr(scanner, "_get_docker_daemon_size_mb", fake_daemon_size)
        monkeypatch.setattr(scanner, "_get_path_size_mb", lambda p: 5.0)
        monkeypatch.setattr(
            scanner._details_provider, "get_details", lambda service_type, path: {}
        )

        scanner._analyze_service_path(ServiceType.NPM, _home_path(".npm"))

        assert called["count"] == 0

    def test_docker_usage_reports_reclaimable_without_losing_active_counts(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        scanner = ServiceDataScanner(threshold_mb=1)
        output = (
            '{"Type":"Images","TotalCount":"1799","Active":"136",'
            '"Size":"292.2GB","Reclaimable":"82.84GB (28%)"}\n'
            '{"Type":"Containers","TotalCount":"169","Active":"108",'
            '"Size":"17.39GB","Reclaimable":"764.3MB (4%)"}\n'
            '{"Type":"Local Volumes","TotalCount":"564","Active":"66",'
            '"Size":"125.1GB","Reclaimable":"89.81GB (71%)"}\n'
            '{"Type":"Build Cache","TotalCount":"536","Active":"0",'
            '"Size":"70.88GB","Reclaimable":"64.73GB"}'
        )
        calls = {"count": 0}

        def fake_run(*args, **kwargs):
            calls["count"] += 1

            class Result:
                returncode = 0
                stdout = output

            return Result()

        monkeypatch.setattr(
            "fixos.diagnostics.service_scanner.subprocess.run", fake_run
        )

        usage = scanner._get_docker_daemon_usage()
        cached = scanner._get_docker_daemon_usage()

        assert usage is cached
        assert calls["count"] == 1
        assert usage["size_gb"] > 500
        assert 237 < usage["reclaimable_gb"] < 239
        details = scanner._docker_usage_details(usage)
        assert details["usage"]["Images"]["active"] == 136
        assert details["usage"]["Local Volumes"]["reclaimable_gb"] == 89.81
        assert details["measurement_source"] == "docker-system-df"
        assert (tmp_path / "fixos" / "docker-usage.json").exists()


class TestServicePathTargets:
    def test_conda_paths_scan_package_cache_only(self):
        paths = ServiceDataScanner.SERVICE_PATHS[ServiceType.CONDA]
        assert paths
        assert all("pkgs" in path for path in paths)
        assert "~/miniconda3" not in paths

    def test_ollama_paths_avoid_whole_system_tree(self):
        paths = ServiceDataScanner.SERVICE_PATHS[ServiceType.OLLAMA]
        assert paths
        assert "/usr/share/ollama" not in paths
        assert "~/.ollama/models" in paths

    def test_jetbrains_paths_target_cache_directories(self):
        paths = ServiceDataScanner.SERVICE_PATHS[ServiceType.JETBRAINS]
        assert "~/.cache/JetBrains" in paths
        assert "~/.JetBrains" not in paths

    def test_uv_paths_never_include_installed_tools_or_python_runtimes(self):
        paths = ServiceDataScanner.SERVICE_PATHS[ServiceType.UV]

        assert paths == ["~/.cache/uv"]
        assert "~/.local/share/uv" not in paths

    def test_pnpm_paths_target_store_not_installed_tools(self):
        paths = ServiceDataScanner.SERVICE_PATHS[ServiceType.PNPM]

        assert "~/.local/share/pnpm/store" in paths
        assert "~/.local/share/pnpm" not in paths

    def test_npm_paths_and_command_cover_npx_download_cache(self):
        paths = ServiceDataScanner.SERVICE_PATHS[ServiceType.NPM]
        command = ServiceCleaner.get_cleanup_command(ServiceType.NPM, paths[0])

        assert "~/.npm/_npx" in paths
        assert "~/.npm/_npx" in command

    def test_cargo_paths_scan_only_downloaded_archive_cache(self):
        paths = ServiceDataScanner.SERVICE_PATHS[ServiceType.CARGO]
        command = ServiceCleaner.get_cleanup_command(ServiceType.CARGO, paths[0])

        assert paths == ["~/.cargo/registry/cache"]
        assert "~/.cargo/registry/cache" in command
        assert "~/.cargo/registry" not in paths
        assert "~/.cargo/git" not in paths

    def test_cargo_scan_ignores_registry_index_and_src_without_archive_cache(
        self, tmp_path, monkeypatch
    ):
        cargo_root = tmp_path / ".cargo"
        (cargo_root / "registry" / "index").mkdir(parents=True)
        (cargo_root / "registry" / "src").mkdir(parents=True)
        (cargo_root / "registry" / "src" / "crate.rs").write_bytes(b"x" * 2048)
        (cargo_root / "git").mkdir(parents=True)
        archive_cache = cargo_root / "registry" / "cache"
        monkeypatch.setitem(
            ServiceDataScanner.SERVICE_PATHS,
            ServiceType.CARGO,
            [str(archive_cache)],
        )

        assert ServiceDataScanner(threshold_mb=0).scan_service(ServiceType.CARGO) == []

        archive_cache.mkdir(parents=True)
        (archive_cache / "demo-1.0.0.crate").write_bytes(b"c" * 4096)
        entries = ServiceDataScanner(threshold_mb=0).scan_service(ServiceType.CARGO)
        assert [entry.path for entry in entries] == [str(archive_cache)]


class TestIncompleteMeasurementReporting:
    def test_measure_tree_errors_with_nonzero_bytes_marked_incomplete_and_not_cleanable(
        self, tmp_path, monkeypatch
    ):
        cache = tmp_path / "pip"
        cache.mkdir()
        monkeypatch.setitem(
            ServiceDataScanner.SERVICE_PATHS, ServiceType.PIP, [str(cache)]
        )
        scanner = ServiceDataScanner(threshold_mb=100)
        monkeypatch.setattr(
            scanner._details_provider, "get_details", lambda *args: {}
        )
        monkeypatch.setattr(
            "fixos.diagnostics.service_scanner.measure_tree",
            lambda path, native=True: {
                "bytes": 150 * 1024 * 1024,
                "entries": 5,
                "mtime_ns": 0,
                "atime_ns": 0,
                "errors": ["/cache/secret: Permission denied"],
            },
        )

        entries = scanner.scan_service(ServiceType.PIP)

        assert len(entries) == 1
        entry = entries[0]
        assert entry.details["size_unknown"] is True
        assert entry.details["measurement_incomplete"] is True
        assert entry.details["measurement_errors"] == [
            "/cache/secret: Permission denied"
        ]
        assert entry.details["measurement_source"] == "measure_tree"
        assert entry.can_cleanup is False
        assert entry.cleanup_command == ""
        assert entry.safe_to_cleanup is False
        assert entry.risk_level == "review"
        assert any("Permission denied" in w for w in scanner.scan_warnings)

    def test_measure_tree_errors_below_threshold_retained_by_scan_service(
        self, tmp_path, monkeypatch
    ):
        cache = tmp_path / "pip"
        cache.mkdir()
        monkeypatch.setitem(
            ServiceDataScanner.SERVICE_PATHS, ServiceType.PIP, [str(cache)]
        )
        scanner = ServiceDataScanner(threshold_mb=100)
        monkeypatch.setattr(
            scanner._details_provider, "get_details", lambda *args: {}
        )
        monkeypatch.setattr(
            "fixos.diagnostics.service_scanner.measure_tree",
            lambda path, native=True: {
                "bytes": 1024,
                "entries": 1,
                "mtime_ns": 0,
                "atime_ns": 0,
                "errors": ["/cache/locked: Permission denied"],
            },
        )

        entries = scanner.scan_service(ServiceType.PIP)

        assert len(entries) == 1
        assert entries[0].details["size_unknown"] is True
        assert entries[0].details["measurement_incomplete"] is True
        assert entries[0].can_cleanup is False
        assert entries[0].safe_to_cleanup is False

    def test_du_nonzero_exit_marked_incomplete_and_blocks_cleanup(
        self, tmp_path, monkeypatch
    ):
        cache = tmp_path / "pip"
        cache.mkdir()
        monkeypatch.setitem(
            ServiceDataScanner.SERVICE_PATHS, ServiceType.PIP, [str(cache)]
        )
        scanner = ServiceDataScanner(threshold_mb=100)
        monkeypatch.setattr(
            scanner._details_provider, "get_details", lambda *args: {}
        )

        def fail_measure(*args, **kwargs):
            raise OSError("native unavailable")

        def fake_du(cmd, **kwargs):
            return subprocess.CompletedProcess(
                cmd,
                1,
                stdout=f"2048\t{cache}\n",
                stderr="du: cannot read directory: Permission denied",
            )

        monkeypatch.setattr(
            "fixos.diagnostics.service_scanner.measure_tree", fail_measure
        )
        monkeypatch.setattr(
            "fixos.diagnostics.service_scanner.subprocess.run", fake_du
        )

        assert scanner._get_path_size_mb(str(cache)) == 2.0
        entries = scanner.scan_service(ServiceType.PIP)

        assert len(entries) == 1
        entry = entries[0]
        assert entry.size_mb == 2.0
        assert entry.details["size_unknown"] is True
        assert entry.details["measurement_incomplete"] is True
        assert entry.details["measurement_source"] == "du"
        assert entry.can_cleanup is False
        assert entry.cleanup_command == ""
        assert entry.safe_to_cleanup is False

    def test_analysis_error_below_threshold_retained_by_scan_service(
        self, tmp_path, monkeypatch
    ):
        cache = tmp_path / "pip"
        cache.mkdir()
        monkeypatch.setitem(
            ServiceDataScanner.SERVICE_PATHS, ServiceType.PIP, [str(cache)]
        )
        scanner = ServiceDataScanner(threshold_mb=500)

        def blow_up(*args, **kwargs):
            raise RuntimeError("disk io failure")

        monkeypatch.setattr(scanner, "measure_service_size_mb", blow_up)

        entries = scanner.scan_service(ServiceType.PIP)

        assert len(entries) == 1
        entry = entries[0]
        assert entry.details["error"] == "disk io failure"
        assert entry.details["size_unknown"] is True
        assert entry.details["measurement_incomplete"] is True
        assert entry.details["measurement_errors"] == ["disk io failure"]
        assert entry.can_cleanup is False
        assert entry.safe_to_cleanup is False
        assert any("disk io failure" in w for w in scanner.scan_warnings)

    def test_merge_preserves_incomplete_and_error_state_and_blocks_cleanup(
        self, tmp_path, monkeypatch
    ):
        path_a = tmp_path / "profile-a"
        path_b = tmp_path / "profile-b"
        path_a.mkdir()
        path_b.mkdir()
        monkeypatch.setitem(
            ServiceDataScanner.SERVICE_PATHS,
            ServiceType.CHROME,
            [str(path_a), str(path_b)],
        )
        scanner = ServiceDataScanner(threshold_mb=100)
        monkeypatch.setattr(
            scanner._details_provider, "get_details", lambda *args: {}
        )
        monkeypatch.setattr(ServiceCleaner, "get_risk_level", lambda *args: "review")
        monkeypatch.setattr(
            ServiceCleaner, "get_cleanup_command", lambda st, p: f"rm -rf {p}"
        )

        def fake_measure(path, native=True):
            if str(path) == str(path_a):
                return {
                    "bytes": 500 * 1024 * 1024,
                    "entries": 10,
                    "mtime_ns": 0,
                    "atime_ns": 0,
                    "errors": [],
                }
            return {
                "bytes": 1 * 1024 * 1024,
                "entries": 1,
                "mtime_ns": 0,
                "atime_ns": 0,
                "errors": ["denied"],
            }

        monkeypatch.setattr(
            "fixos.diagnostics.service_scanner.measure_tree", fake_measure
        )

        entries = scanner.scan_service(ServiceType.CHROME)

        assert len(entries) == 1
        merged = entries[0]
        assert merged.details["size_unknown"] is True
        assert merged.details["measurement_incomplete"] is True
        assert merged.details["incomplete_paths"] == [str(path_b)]
        assert merged.details["measurement_errors"] == ["denied"]
        assert merged.details["error"] == "denied"
        assert merged.can_cleanup is False
        assert merged.cleanup_command == ""
        assert merged.safe_to_cleanup is False

    def test_complete_measurement_behavior_unchanged(self, tmp_path, monkeypatch):
        cache = tmp_path / "pip"
        cache.mkdir()
        monkeypatch.setitem(
            ServiceDataScanner.SERVICE_PATHS, ServiceType.PIP, [str(cache)]
        )
        scanner = ServiceDataScanner(threshold_mb=100)
        monkeypatch.setattr(
            scanner._details_provider, "get_details", lambda *args: {}
        )
        monkeypatch.setattr(
            "fixos.diagnostics.service_scanner.measure_tree",
            lambda path, native=True: {
                "bytes": 250 * 1024 * 1024,
                "entries": 10,
                "mtime_ns": 0,
                "atime_ns": 0,
                "errors": [],
            },
        )

        entries = scanner.scan_service(ServiceType.PIP)

        assert len(entries) == 1
        entry = entries[0]
        assert entry.size_mb == 250.0
        assert entry.safe_to_cleanup is True
        assert entry.can_cleanup is True
        assert entry.risk_level == "safe"
        assert "size_unknown" not in entry.details
        assert "measurement_incomplete" not in entry.details
        assert scanner.scan_warnings == []


class TestOverlappingRootsAndSymlinkDeduplication:
    def test_service_paths_align_with_cleanup_scope_and_drop_duplicates(self):
        assert "~/.pub-cache" not in ServiceDataScanner.SERVICE_PATHS[ServiceType.FLUTTER]
        assert "~/.pub-cache" in ServiceDataScanner.SERVICE_PATHS[ServiceType.DART]
        assert "~/VirtualBox VMs" not in ServiceDataScanner.SERVICE_PATHS[ServiceType.VAGRANT]
        assert "~/VirtualBox VMs" in ServiceDataScanner.SERVICE_PATHS[ServiceType.VBOX]
        assert "~/.config/Code/CachedData" in ServiceDataScanner.SERVICE_PATHS[ServiceType.VSCODE]

    def test_scan_service_deduplicates_symlink_aliases_within_service(self, tmp_path, monkeypatch):
        real_dir = tmp_path / "cache" / "thumbnails"
        real_dir.mkdir(parents=True)
        alias = tmp_path / "legacy-thumbnails"
        alias.symlink_to(real_dir)
        monkeypatch.setitem(
            ServiceDataScanner.SERVICE_PATHS,
            ServiceType.THUMBNAILS,
            [str(real_dir), str(alias)],
        )
        measured_paths: list[str] = []

        def fake_measure(path, native=True):
            measured_paths.append(str(path))
            return {
                "bytes": 200 * 1024 * 1024,
                "entries": 5,
                "mtime_ns": 0,
                "atime_ns": 0,
                "errors": [],
            }

        monkeypatch.setattr("fixos.diagnostics.service_scanner.measure_tree", fake_measure)
        scanner = ServiceDataScanner(threshold_mb=50)
        monkeypatch.setattr(scanner._details_provider, "get_details", lambda *args: {})

        entries = scanner.scan_service(ServiceType.THUMBNAILS)

        assert len(entries) == 1
        assert entries[0].size_mb == 200.0
        assert len(measured_paths) == 1

    def test_merge_service_entries_does_not_double_count_nested_same_risk_paths(self, tmp_path):
        parent = tmp_path / "chrome"
        child = parent / "Cache"
        child.mkdir(parents=True)
        scanner = ServiceDataScanner(threshold_mb=50)

        merged = scanner._merge_service_entries([
            ServiceDataInfo(
                service_type=ServiceType.CHROME,
                name="Chrome",
                path=str(parent),
                size_mb=500.0,
                size_gb=0.488,
                description="Chrome",
                can_cleanup=True,
                cleanup_command="cmd",
                preview_command="prev",
                safe_to_cleanup=True,
                risk_level="safe",
            ),
            ServiceDataInfo(
                service_type=ServiceType.CHROME,
                name="Chrome",
                path=str(child),
                size_mb=150.0,
                size_gb=0.146,
                description="Chrome cache",
                can_cleanup=True,
                cleanup_command="cmd",
                preview_command="prev",
                safe_to_cleanup=True,
                risk_level="safe",
            ),
        ])

        assert merged.size_mb == 500.0
        assert merged.details["deduplicated_overlaps"] == [str(child)]
        assert set(merged.details["paths"]) == {str(parent), str(child)}

    def test_steam_cross_risk_merge_deducts_nested_safe_caches_same_fs(self, tmp_path, monkeypatch):
        steam_root = tmp_path / "Steam"
        shadercache = steam_root / "steamapps" / "shadercache"
        appcache = steam_root / "appcache"
        shadercache.mkdir(parents=True)
        appcache.mkdir(parents=True)

        sizes = {
            str(steam_root): 1000.0,
            str(shadercache): 200.0,
            str(appcache): 100.0,
        }
        monkeypatch.setitem(
            ServiceDataScanner.SERVICE_PATHS,
            ServiceType.STEAM,
            [str(shadercache), str(appcache), str(steam_root)],
        )
        scanner = ServiceDataScanner(threshold_mb=50)
        monkeypatch.setattr(scanner, "_get_path_size_mb", lambda p: sizes.get(p, 0.0))
        monkeypatch.setattr(scanner._details_provider, "get_details", lambda *args: {})
        monkeypatch.setattr(
            ServiceCleaner,
            "get_risk_level",
            staticmethod(
                lambda st, p=None: (
                    "safe" if str(p or "").endswith(("shadercache", "appcache")) else "dangerous"
                )
            ),
        )

        entries = scanner.scan_service(ServiceType.STEAM)

        assert len(entries) == 2
        total_mb = round(sum(e.size_mb for e in entries), 2)
        assert total_mb == 1000.0
        dangerous = next(e for e in entries if e.risk_level == "dangerous")
        assert dangerous.size_mb == 700.0
        assert dangerous.details["gross_size_mb"] == 1000.0
        assert dangerous.details["overlap_deducted_mb"] == 300.0

    def test_cross_mount_child_is_not_deducted_from_parent(self, tmp_path, monkeypatch):
        parent = tmp_path / "parent"
        child = parent / "mount"
        child.mkdir(parents=True)
        monkeypatch.setattr(
            ServiceDataScanner,
            "_same_filesystem",
            staticmethod(lambda p, c: False),
        )
        scanner = ServiceDataScanner(threshold_mb=50)

        entries = scanner._deduct_nested_child_sizes([
            ServiceDataInfo(
                service_type=ServiceType.STEAM,
                name="Steam",
                path=str(parent),
                size_mb=900.0,
                size_gb=0.879,
                description="parent",
                can_cleanup=False,
                cleanup_command="",
                preview_command="",
                safe_to_cleanup=False,
                risk_level="dangerous",
            ),
            ServiceDataInfo(
                service_type=ServiceType.STEAM,
                name="Steam",
                path=str(child),
                size_mb=200.0,
                size_gb=0.195,
                description="child mount",
                can_cleanup=True,
                cleanup_command="rm -rf",
                preview_command="",
                safe_to_cleanup=True,
                risk_level="safe",
            ),
        ])

        assert [e.size_mb for e in entries] == [900.0, 200.0]

    def test_scan_all_services_deduplicates_cross_service_symlink_alias(self, tmp_path, monkeypatch):
        target = tmp_path / "pip-cache"
        target.mkdir()
        alias = tmp_path / "go-pkg"
        alias.symlink_to(target)

        monkeypatch.setattr(
            ServiceDataScanner,
            "SERVICE_PATHS",
            {ServiceType.PIP: [str(target)], ServiceType.GO: [str(alias)]},
        )
        scanner = ServiceDataScanner(threshold_mb=50)
        monkeypatch.setattr(scanner, "_get_path_size_mb", lambda p: 300.0)
        monkeypatch.setattr(scanner._details_provider, "get_details", lambda *args: {})
        monkeypatch.setattr(
            "fixos.diagnostics.cache_discovery.discover_additional_caches",
            lambda *args, **kwargs: [],
        )

        results = scanner.scan_all_services()

        assert len(results) == 1
        assert results[0].size_mb == 300.0
