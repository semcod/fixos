"""Unit tests for the target-driven cleanup ladder (ticket-093)."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pytest
from click.testing import CliRunner

from fixos.cli import cleanup_cmd
from fixos.cli._cleanup_free_target import (
    TierResult,
    docker_call,
    find_stale_release_caches,
    free_bytes,
    remove_release_caches,
    run_free_target_ladder,
)
from fixos.diagnostics import quick_snapshot


@pytest.fixture(autouse=True)
def _no_real_docker_tiers(monkeypatch):
    """A ladder test that forgets a stub must never prune the host's Docker."""
    monkeypatch.setattr(
        cleanup_cmd,
        "docker_remove_ephemeral_unused_images",
        lambda **_: TierResult("docker-ephemeral-images"),
    )
    monkeypatch.setattr(
        cleanup_cmd, "docker_buildcache_tier", lambda **_: TierResult("docker-buildcache")
    )
    # Results must not depend on how full the real /tmp is.
    monkeypatch.setattr(quick_snapshot, "tmp_inode_pressure_percent", lambda: 10.0)


# ── free_bytes ────────────────────────────────────────────────────────────


def test_free_bytes_matches_statvfs():
    stat = os.statvfs("/")
    assert free_bytes("/") == stat.f_bavail * stat.f_frsize
    assert free_bytes("/nonexistent-path-xyz") == 0


# ── run_free_target_ladder ────────────────────────────────────────────────


def test_ladder_stops_as_soon_as_goal_reached():
    # Convention: one free_fn() call at start plus one before and one after
    # each tier.
    free_values = iter(
        [2 * 1024**3, 4 * 1024**3, 8 * 1024**3, 8 * 1024**3, 12 * 1024**3]
    )
    calls = []

    def free_fn():
        return next(free_values)

    def tier(name, freed_marker):
        def _tier():
            calls.append(freed_marker)
            return TierResult(name)

        return _tier

    report = run_free_target_ladder(
        10.0,
        tiers=[tier("a", 1), tier("b", 2), tier("c", 3)],
        free_fn=free_fn,
        echo=lambda _msg: None,
    )
    assert calls == [1, 2]  # third tier never runs
    assert report.goal_reached
    assert [t.name for t in report.tiers] == ["a", "b"]
    assert report.tiers[-1].bytes_freed == 4 * 1024**3


def test_ladder_runs_all_tiers_when_goal_unmet():
    free_values = iter([1024, 2048, 3072, 4096, 5120])

    def free_fn():
        return next(free_values)

    report = run_free_target_ladder(
        10.0,
        tiers=[lambda: TierResult("a"), lambda: TierResult("b")],
        free_fn=free_fn,
        echo=lambda _msg: None,
    )
    assert not report.goal_reached
    assert len(report.tiers) == 2


@pytest.mark.parametrize("dry_run, attempted", [(True, True), (False, False)])
def test_ladder_does_not_attribute_space_to_nonexecuting_tiers(dry_run, attempted):
    free_values = iter([1024, 1024, 2048])
    messages = []
    report = run_free_target_ladder(
        1,
        tiers=[lambda: TierResult("example", attempted=attempted)],
        free_fn=lambda: next(free_values),
        echo=messages.append,
        dry_run=dry_run,
    )
    assert report.started_free_bytes == 1024
    assert report.ended_free_bytes == 2048
    assert report.tiers[0].bytes_freed == 0
    assert "zwolniono" not in messages[0]


def test_ladder_skips_tiers_already_at_goal():
    def free_fn():
        return 20 * 1024**3

    ran = []

    def _tier():
        ran.append(1)
        return TierResult("a")

    report = run_free_target_ladder(
        10.0, tiers=[_tier], free_fn=free_fn, echo=lambda _msg: None
    )
    assert not ran
    assert report.goal_reached


def test_ladder_dry_run_measures_all_tiers():
    free_values = iter([1024, 5 * 1024**3, 9 * 1024**3])

    def free_fn():
        return next(free_values)

    ran = []

    def _tier():
        ran.append(1)
        return TierResult("a")

    run_free_target_ladder(
        8.0,
        tiers=[_tier],
        free_fn=free_fn,
        echo=lambda _msg: None,
        dry_run=True,
    )
    # dry-run never breaks early on measured deltas
    assert ran == [1]


# ── stale release caches ──────────────────────────────────────────────────


def _make_release_tree(
    root: Path, owner: str, name: str, age_days: float, payload=b"x" * 4096
):
    entry = root / owner / "releases" / name
    entry.mkdir(parents=True)
    (entry / "payload.bin").write_bytes(payload)
    stamp = time.time() - age_days * 86400
    os.utime(entry, (stamp, stamp))
    return entry


def test_find_stale_release_caches_preserves_writable_old_entries(tmp_path):
    old = _make_release_tree(tmp_path, "agent-a", "rel-old", age_days=10)
    _make_release_tree(tmp_path, "agent-a", "rel-new", age_days=1)
    removable, protected = find_stale_release_caches(share_root=tmp_path, min_days=7.0)
    assert removable == []
    assert [e["path"] for e in protected] == [old]
    assert protected[0]["reason"] == "persistent deployment/rollback data"
    assert protected[0]["size_measured"] is False


@pytest.mark.parametrize("parent_name", ["releases", "release", "snapshots"])
def test_old_release_referenced_by_unit_and_current_link_is_preserved(tmp_path, parent_name, monkeypatch):
    share = tmp_path / "share"
    release = share / "agent" / parent_name / "pinned"
    release.mkdir(parents=True)
    payload = release / "worker.py"
    payload.write_text("# immutable deployed worker\n")
    stamp = time.time() - 8 * 86400
    os.utime(release, (stamp, stamp))
    (release.parent / "current").symlink_to(release, target_is_directory=True)
    unit = tmp_path / "worker.service"
    unit.write_text(f"[Service]\nExecStart=/usr/bin/python3 {payload}\nWorkingDirectory={release}\n")
    original_iterdir = Path.iterdir

    def no_payload_walk(path):
        assert path != release, "protected payloads must not be traversed to estimate space"
        return original_iterdir(path)

    monkeypatch.setattr(Path, "iterdir", no_payload_walk)
    removable, protected = find_stale_release_caches(share_root=share)
    assert removable == []
    assert [entry["path"] for entry in protected] == [release]
    assert remove_release_caches(protected) == 0
    assert payload.read_text() == "# immutable deployed worker\n"


def test_find_stale_release_caches_reports_readonly_as_protected(tmp_path):
    old = _make_release_tree(tmp_path, "agent-b", "rel-locked", age_days=30)
    parent = old.parent
    os.chmod(parent, 0o555)
    try:
        removable, protected = find_stale_release_caches(
            share_root=tmp_path, min_days=7.0
        )
        assert removable == []
        assert [e["path"] for e in protected] == [old]
    finally:
        os.chmod(parent, 0o755)


def test_readonly_protection_also_holds_under_root(tmp_path, monkeypatch):
    # CI distro jobs run as root, where os.access(W_OK) is always True;
    # the write-bit check must still classify the tree as protected.
    old = _make_release_tree(tmp_path, "agent-e", "rel-root", age_days=30)
    parent = old.parent
    os.chmod(parent, 0o555)
    monkeypatch.setattr(os, "access", lambda *_a, **_k: True)
    try:
        removable, protected = find_stale_release_caches(
            share_root=tmp_path, min_days=7.0
        )
        assert removable == []
        assert [e["path"] for e in protected] == [old]
    finally:
        os.chmod(parent, 0o755)


def test_remove_release_caches_rejects_precomputed_and_forged_candidates(tmp_path, monkeypatch):
    kept = _make_release_tree(tmp_path, "agent-c", "rel-busy", age_days=30)
    other = tmp_path / "Documents"
    other.mkdir()
    payload = other / "important.txt"
    payload.write_text("keep")

    def forbidden_delete(*_args, **_kwargs):
        pytest.fail("release cleanup must never attempt recursive deletion")

    monkeypatch.setattr("shutil.rmtree", forbidden_delete)
    reclaimed = remove_release_caches(
        [
            {"path": kept, "size_bytes": 123},
            {"path": other, "size_bytes": 456},
        ]
    )
    assert reclaimed == 0
    assert kept.exists()
    assert payload.read_text() == "keep"


def test_remove_release_caches_refuses_readonly_even_under_root(tmp_path, monkeypatch):
    entry = _make_release_tree(tmp_path, "agent-f", "rel-locked", age_days=30)
    os.chmod(entry, 0o555)
    monkeypatch.setattr(os, "access", lambda *_a, **_k: True)
    try:
        reclaimed = remove_release_caches([{"path": entry, "size_bytes": 100}])
        assert reclaimed == 0
        assert entry.exists()
    finally:
        os.chmod(entry, 0o755)


def test_remove_release_caches_dry_run_keeps_everything(tmp_path):
    entry = _make_release_tree(tmp_path, "agent-d", "rel-x", age_days=30)
    reclaimed = remove_release_caches(
        [{"path": entry, "size_bytes": 100}], dry_run=True
    )
    assert reclaimed == 0
    assert entry.exists()


# ── docker robustness ─────────────────────────────────────────────────────


def test_docker_call_times_out_instead_of_hanging(monkeypatch):
    def fake_run(*_args, **_kwargs):
        raise subprocess.TimeoutExpired(cmd="docker", timeout=1)

    monkeypatch.setattr(subprocess, "run", fake_run)
    ok, reason = docker_call(["system", "df"], timeout=1)
    assert not ok
    assert "timed out" in reason


def test_docker_call_reports_missing_binary(monkeypatch):
    def fake_run(*_args, **_kwargs):
        raise FileNotFoundError("docker")

    monkeypatch.setattr(subprocess, "run", fake_run)
    ok, reason = docker_call(["ps"])
    assert not ok
    assert "not available" in reason


def test_docker_used_refs_parses_names_and_digests(monkeypatch):
    import fixos.cli._cleanup_free_target as target

    def fake_docker_call(args, timeout=30):
        assert args[:3] == ["ps", "-a", "--format"]
        return True, "sha256:abc123\npostgres:16-alpine\nsha256:abc123\n\n"

    monkeypatch.setattr(target, "docker_call", fake_docker_call)
    used = target._docker_used_image_refs(30)
    assert used == ({"abc123"}, {"postgres:16-alpine"})


@pytest.mark.parametrize("zone", ["UTC", "Asia/Tokyo"])
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-12-18 19:15:36 +0100 CET", 1797617736.0),
        ("2026-12-18 18:15:36 +0000 UTC", 1797617736.0),
        ("2026-08-01 12:00:00 +0200 CEST", 1785578400.0),
        ("N/A", 0.0),
        ("", 0.0),
    ],
)
def test_docker_created_is_read_in_its_own_zone(monkeypatch, zone, value, expected):
    import fixos.cli._cleanup_free_target as target

    with monkeypatch.context() as patch:
        patch.setenv("TZ", zone)
        if hasattr(time, "tzset"):
            time.tzset()
        result = target._parse_docker_created(value)
    if hasattr(time, "tzset"):
        time.tzset()
    assert result == expected


OLD = "2026-01-02 10:00:00 +0100 CET"


def _fake_docker(monkeypatch, images, *, containers=(), local_only=(), refuse=()):
    """Serve ``images`` as ``(id, name, created)`` and record removals."""
    import fixos.cli._cleanup_free_target as target

    removed: list[str] = []

    def fake(args, timeout=30):
        if args[0] == "ps":
            return True, "\n".join(containers)
        if args[0] == "images":
            assert "--no-trunc" in args
            return True, "\n".join("\t".join(row) for row in images)
        if args[:2] == ["image", "inspect"]:
            return True, "\n".join(
                f"{image}\t{0 if image in local_only else 1}" for image in args[4:]
            )
        assert args[0] == "rmi" and "-f" not in args and "--force" not in args
        if set(args[1:]) & set(refuse):
            return False, "conflict: image is being used"
        removed.extend(args[1:])
        return True, ""

    monkeypatch.setattr(target, "docker_call", fake)
    return target.docker_remove_unused_old_images, removed


def _image(digit: str) -> str:
    return "sha256:" + digit * 64


def test_docker_old_images_go_and_new_or_local_ones_stay(monkeypatch):
    fresh = time.strftime("%Y-%m-%d %H:%M:%S +0000 UTC", time.gmtime())
    remove, removed = _fake_docker(
        monkeypatch,
        [
            (_image("a"), "old:1", OLD),
            (_image("b"), "fresh:1", fresh),
            (_image("c"), "built-here:1", OLD),
            (_image("d"), "broken-date:1", "yesterday"),
        ],
        local_only={_image("c")},
    )
    result = remove(min_days=14)
    assert removed == ["old:1"]
    assert result.attempted
    assert result.note == (
        "usunięto obrazów: 1, zachowano obrazów istniejących tylko lokalnie: 1, "
        "pominięto obrazów z nieczytelną datą: 1"
    )


@pytest.mark.parametrize(
    "reference", ["app:latest", "app", "other:2", "a" * 12, _image("a")]
)
def test_docker_image_used_under_any_reference_keeps_all_its_names(monkeypatch, reference):
    remove, removed = _fake_docker(
        monkeypatch,
        [(_image("a"), "app:latest", OLD), (_image("a"), "other:2", OLD)],
        containers=[reference],
    )
    assert remove(min_days=14).note == ""
    assert removed == []


def test_docker_refusal_for_one_image_does_not_stop_the_others(monkeypatch):
    remove, removed = _fake_docker(
        monkeypatch,
        [(_image("a"), "busy:1", OLD), (_image("b"), "old:1", OLD)],
        refuse={"busy:1"},
    )
    assert remove(min_days=14).note == (
        "usunięto obrazów: 1, nie udało się usunąć obrazów: 1, "
        "ostatni błąd rmi: conflict: image is being used"
    )
    assert removed == ["old:1"]


def test_ladder_prints_the_note_of_an_executed_tier():
    lines: list[str] = []
    run_free_target_ladder(
        1,
        tiers=[lambda: TierResult("docker-unused-images", note="usunięto obrazów: 1")],
        free_fn=lambda: 0,
        echo=lines.append,
    )
    assert any("docker-unused-images" in x and "usunięto obrazów: 1" in x for x in lines)


# ── CLI wiring ────────────────────────────────────────────────────────────


def test_free_gb_runs_ladder_and_reports_goal(monkeypatch, tmp_path):
    captured = {}

    def fake_mode(goal_gb, threshold_mb, json_output, dry_run, days):
        captured.update(
            goal_gb=goal_gb,
            threshold_mb=threshold_mb,
            dry_run=dry_run,
            days=days,
        )

    monkeypatch.setattr(cleanup_cmd, "_run_free_target_mode", fake_mode)
    runner = CliRunner()
    result = runner.invoke(
        cleanup_cmd.cleanup_services,
        ["--free-gb", "12", "--dry-run"],
    )
    assert result.exit_code == 0, result.output
    assert captured["goal_gb"] == 12.0
    assert captured["dry_run"] is True


@pytest.mark.parametrize("dry_run", [False, True])
def test_free_target_ladder_preserves_releases_and_continues_cache_tiers(monkeypatch, tmp_path, capsys, dry_run):
    import fixos.cli._cleanup_free_target as target

    release = _make_release_tree(tmp_path, "agent", "old", age_days=30)
    candidates = target.find_stale_release_caches(share_root=tmp_path)
    monkeypatch.setattr(cleanup_cmd, "find_stale_release_caches", lambda: candidates)
    monkeypatch.setattr(target, "free_bytes", lambda *_: 0)
    monkeypatch.setattr(cleanup_cmd, "print_privileged_hints", lambda *_: None)
    monkeypatch.setattr(cleanup_cmd, "_cleanup_tmp", lambda *_a, **_k: None)
    monkeypatch.setattr(cleanup_cmd, "_cleanup_state_old", lambda *_a, **_k: None)
    monkeypatch.setattr(cleanup_cmd, "_cleanup_projects_old", lambda *_a, **_k: None)

    class EmptyScanner:
        def __init__(self, **_kwargs):
            pass

        def get_cleanup_plan(self, **_kwargs):
            return {"safe_to_cleanup": [], "requires_review": [], "dangerous": []}

    monkeypatch.setattr(cleanup_cmd, "ServiceDataScanner", EmptyScanner)
    monkeypatch.setattr(cleanup_cmd, "_execute_yes_cleanup", lambda *_a, **_k: None)
    calls = []

    def cache_tier(name):
        calls.append(name)
        return TierResult(name)

    monkeypatch.setattr(cleanup_cmd, "docker_prune_dangling", lambda **_: cache_tier("dangling"))
    monkeypatch.setattr(cleanup_cmd, "docker_remove_unused_old_images", lambda **_: cache_tier("images"))
    cleanup_cmd._run_free_target_mode(10, 100, False, dry_run, None)
    output = capsys.readouterr().out
    assert "1 starych katalogów zachowanych" in output
    assert "dane wdrożeń i przywracania, nie cache" in output
    assert (release / "payload.bin").read_bytes() == b"x" * 4096
    assert calls == ["dangling", "images"]


@pytest.mark.parametrize("dry_run", [False, True])
def test_free_gb_json_stdout_contains_only_the_ladder_report(monkeypatch, dry_run):
    import fixos.cli._cleanup_free_target as target
    import fixos.cli._cleanup_space as space
    from fixos.diagnostics import state_retention

    class Scanner:
        def __init__(self, **kwargs):
            pass

        def get_cleanup_plan(self, **kwargs):
            return {
                "safe_to_cleanup": [{"name": "Example cache"}],
                "requires_review": [],
                "dangerous": [],
            }

    cleaned = []

    def clean_cache(scanner, service, *, dry_run):
        cleaned.append(dry_run)
        return {"success": True, "space_freed_gb": 0.0, "output": "example progress"}

    monkeypatch.setattr(target, "free_bytes", lambda *_: 0)
    monkeypatch.setattr(cleanup_cmd, "ServiceDataScanner", Scanner)
    monkeypatch.setattr(cleanup_cmd, "_execute_planned_cleanup", clean_cache)
    monkeypatch.setattr(space, "_scan_tmp", lambda **kwargs: [])
    monkeypatch.setattr(state_retention, "scan_state_retention", lambda *_a, **_k: [])
    monkeypatch.setattr(state_retention, "scan_stale_state_stores", lambda *_a, **_k: [])
    monkeypatch.setattr(space, "_scan_unused_projects", lambda **kwargs: [])
    monkeypatch.setattr(cleanup_cmd, "find_stale_release_caches", lambda: ([], []))
    monkeypatch.setattr(
        cleanup_cmd, "docker_prune_dangling", lambda **_: TierResult("docker-dangling")
    )
    monkeypatch.setattr(
        cleanup_cmd, "docker_remove_unused_old_images", lambda **_: TierResult("docker-unused-images")
    )

    args = ["--free-gb", "10", "--json"]
    if dry_run:
        args.append("--dry-run")
    result = CliRunner().invoke(cleanup_cmd.cleanup_services, args)

    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert report["goal_gb"] == 10 and report["goal_reached"] is False
    assert len(report["tiers"]) == 9
    assert "Czyszczenie Example cache" in result.stderr
    assert "Brakuje" in result.stderr
    assert cleaned == [dry_run]


def test_free_gb_rejects_other_actions():
    runner = CliRunner()
    result = runner.invoke(
        cleanup_cmd.cleanup_services,
        ["--free-gb", "10", "--docker-old"],
    )
    assert result.exit_code != 0
    assert "osobną akcję" in result.output


def test_free_target_ladder_runs_7d_state_and_unused_projects_tiers(monkeypatch, tmp_path):
    import fixos.cli._cleanup_free_target as target

    monkeypatch.setattr(cleanup_cmd, "find_stale_release_caches", lambda: ([], []))
    monkeypatch.setattr(target, "free_bytes", lambda *_: 0)
    monkeypatch.setattr(cleanup_cmd, "print_privileged_hints", lambda *_: None)
    monkeypatch.setattr(cleanup_cmd, "_cleanup_tmp", lambda *_a, **_k: None)

    class EmptyScanner:
        def __init__(self, **_kwargs):
            pass

        def get_cleanup_plan(self, **_kwargs):
            return {"safe_to_cleanup": [], "requires_review": [], "dangerous": []}

    monkeypatch.setattr(cleanup_cmd, "ServiceDataScanner", EmptyScanner)
    monkeypatch.setattr(cleanup_cmd, "_execute_yes_cleanup", lambda *_a, **_k: None)
    monkeypatch.setattr(cleanup_cmd, "docker_prune_dangling", lambda **_: TierResult("dangling"))
    monkeypatch.setattr(
        cleanup_cmd, "docker_remove_unused_old_images", lambda **_: TierResult("images")
    )

    state_days = []
    project_days = []
    monkeypatch.setattr(
        cleanup_cmd,
        "_cleanup_state_old",
        lambda *_a, **kw: state_days.append(kw.get("days")),
    )
    monkeypatch.setattr(
        cleanup_cmd,
        "_cleanup_projects_old",
        lambda *_a, **kw: project_days.append(kw.get("days")),
    )

    cleanup_cmd._run_free_target_mode(10, 100, False, False, None)
    assert state_days == [7]
    assert project_days == [7]



def test_threshold_gb_keeps_per_service_semantics(monkeypatch):
    # --threshold-gb must still only override the scan threshold (regression
    # guard for the trap fixed in ticket-093).
    seen = {}

    class FakeScanner:
        def __init__(self, threshold_mb):
            seen["threshold_mb"] = threshold_mb

        def get_cleanup_plan(self, selected_services=None):
            return {
                "services": [],
                "services_found": 0,
                "safe_to_cleanup": [],
                "requires_review": [],
                "dangerous": [],
            }

    monkeypatch.setattr(cleanup_cmd, "ServiceDataScanner", FakeScanner)
    runner = CliRunner()
    result = runner.invoke(
        cleanup_cmd.cleanup_services, ["--threshold-gb", "2", "--list"]
    )
    assert result.exit_code == 0, result.output
    assert seen["threshold_mb"] == 2048


def test_syslog_rotation_candidates_and_cleanup_yes(monkeypatch, tmp_path):
    import fixos.cli._cleanup_space as space

    (tmp_path / "syslog").write_text("active log", encoding="utf-8")
    (tmp_path / "syslog.1").write_bytes(b"a" * 100)
    (tmp_path / "syslog.2.gz").write_bytes(b"b" * 200)
    (tmp_path / "syslog.link.gz").symlink_to(tmp_path / "syslog.2.gz")

    candidates = space._syslog_rotation_candidates(log_dir=tmp_path)
    assert [c["description"] for c in candidates] == ["syslog.1", "syslog.2.gz"]

    seen_cmds = []

    def fake_run_cmd(cmd, timeout=60):
        seen_cmds.append(cmd)
        return type("Res", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    monkeypatch.setattr(space, "_run_cmd", fake_run_cmd)
    space._cleanup_syslog(False, False, False, True, log_dir=tmp_path)
    assert seen_cmds == [
        ["sudo", "-n", "rm", "-f", "--", str(tmp_path / "syslog.1"), str(tmp_path / "syslog.2.gz")]
    ]


def test_snap_old_uses_sudo_noninteractive_with_yes(monkeypatch):
    import fixos.cli._cleanup_space as space

    monkeypatch.setattr(
        space,
        "_snap_disabled_revisions",
        lambda: [
            {
                "description": "firefox (rewizja 123)",
                "note": "v1",
                "size_bytes": 1000,
                "command": ["sudo", "snap", "remove", "firefox", "--revision", "123"],
            }
        ],
    )
    seen_cmds = []
    monkeypatch.setattr(
        space,
        "_run_cmd",
        lambda cmd, timeout=300: seen_cmds.append(cmd)
        or type("Res", (), {"returncode": 0, "stdout": "", "stderr": ""})(),
    )

    space._cleanup_snap_old(False, False, False, True)
    assert seen_cmds == [["sudo", "-n", "snap", "remove", "firefox", "--revision", "123"]]


def test_free_gb_yes_runs_privileged_tiers_when_sudo_n_available(monkeypatch, tmp_path):
    import fixos.cli._cleanup_free_target as target
    import fixos.cli._cleanup_space as space
    from fixos.diagnostics import state_retention

    class EmptyScanner:
        def __init__(self, **_kwargs):
            pass

        def get_cleanup_plan(self, **_kwargs):
            return {"safe_to_cleanup": [], "requires_review": [], "dangerous": []}

    monkeypatch.setattr(target, "free_bytes", lambda *_: 0)
    monkeypatch.setattr(target, "sudo_noninteractive_available", lambda: True)
    monkeypatch.setattr(cleanup_cmd, "ServiceDataScanner", EmptyScanner)
    monkeypatch.setattr(space, "_scan_tmp", lambda **kwargs: [])
    monkeypatch.setattr(state_retention, "scan_state_retention", lambda *_a, **_k: [])
    monkeypatch.setattr(state_retention, "scan_stale_state_stores", lambda *_a, **_k: [])
    monkeypatch.setattr(space, "_scan_unused_projects", lambda **kwargs: [])
    monkeypatch.setattr(cleanup_cmd, "find_stale_release_caches", lambda: ([], []))
    monkeypatch.setattr(cleanup_cmd, "docker_prune_dangling", lambda **_: TierResult("docker-dangling"))
    monkeypatch.setattr(
        cleanup_cmd, "docker_remove_unused_old_images", lambda **_: TierResult("docker-unused-images")
    )

    called = []
    monkeypatch.setattr(
        target,
        "journal_vacuum_tier",
        lambda **kw: called.append(("journal", kw)) or TierResult("journal-vacuum", attempted=True),
    )
    monkeypatch.setattr(
        target,
        "snap_old_tier",
        lambda **kw: called.append(("snap", kw)) or TierResult("snap-old", attempted=True),
    )
    monkeypatch.setattr(
        target,
        "syslog_rotations_tier",
        lambda **kw: called.append(("syslog", kw)) or TierResult("syslog-rotations", attempted=True),
    )

    res = CliRunner().invoke(cleanup_cmd.cleanup_services, ["--free-gb", "10", "--yes", "--json"])
    assert res.exit_code == 0, res.output
    report = json.loads(res.stdout)
    names = [t["name"] for t in report["tiers"]]
    assert names[6:9] == ["journal-vacuum", "snap-old", "syslog-rotations"]
    assert names.index("journal-vacuum") < names.index("safe-service-caches")
    assert all(kw["interactive"] is False for _, kw in called)
    assert "zostały już sprawdzone" in res.stderr

    called.clear()
    res_no_priv = CliRunner().invoke(
        cleanup_cmd.cleanup_services,
        ["--free-gb", "10", "--yes", "--no-privileged", "--json"],
    )
    assert res_no_priv.exit_code == 0, res_no_priv.output
    assert len(json.loads(res_no_priv.stdout)["tiers"]) == 9
    assert called == []


def test_free_gb_runs_cheap_tiers_before_bounded_service_scan(monkeypatch):
    import fixos.cli._cleanup_free_target as target
    import fixos.cli._cleanup_space as space
    from fixos.diagnostics import state_retention

    order = []

    def record(name):
        order.append(name)
        return TierResult(name)

    class RecordingScanner:
        def __init__(self, **_kwargs):
            pass

        def get_cleanup_plan(self, **_kwargs):
            order.append("service-scan")
            return {"safe_to_cleanup": [], "requires_review": [], "dangerous": []}

    monkeypatch.setattr(target, "free_bytes", lambda *_: 0)
    monkeypatch.setattr(cleanup_cmd, "ServiceDataScanner", RecordingScanner)
    monkeypatch.setattr(cleanup_cmd, "_execute_yes_cleanup", lambda *_a, **_k: None)
    monkeypatch.setattr(cleanup_cmd, "find_stale_release_caches", lambda: ([], []))
    monkeypatch.setattr(cleanup_cmd, "docker_prune_dangling", lambda **_: record("docker-dangling"))
    monkeypatch.setattr(
        cleanup_cmd,
        "docker_remove_unused_old_images",
        lambda **_: record("docker-unused-images"),
    )
    monkeypatch.setattr(space, "_scan_tmp", lambda **kwargs: order.append("tmp") or [])
    monkeypatch.setattr(
        state_retention,
        "scan_state_retention",
        lambda *_a, **_k: order.append("state") or [],
    )
    monkeypatch.setattr(state_retention, "scan_stale_state_stores", lambda *_a, **_k: [])
    monkeypatch.setattr(
        space, "_scan_unused_projects", lambda **kwargs: order.append("projects") or []
    )
    monkeypatch.setattr(cleanup_cmd, "print_privileged_hints", lambda *_: None)

    cleanup_cmd._run_free_target_mode(10, 100, False, False, None)

    scan_index = order.index("service-scan")
    assert order.index("tmp") < scan_index
    assert order.index("docker-dangling") < scan_index
    assert order.index("docker-unused-images") < scan_index
    assert scan_index < order.index("projects")


def test_free_gb_bounds_slow_service_scan_and_reports_progress(monkeypatch, capsys):
    import threading

    import fixos.cli._cleanup_free_target as target
    import fixos.cli._cleanup_space as space
    from fixos.diagnostics import state_retention

    release = threading.Event()
    project_calls = []

    class SlowScanner:
        def __init__(self, **_kwargs):
            pass

        def get_cleanup_plan(self, **_kwargs):
            release.wait(timeout=5)
            return {"safe_to_cleanup": [], "requires_review": [], "dangerous": []}

    monkeypatch.setattr(target, "DEFAULT_SERVICE_SCAN_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(target, "free_bytes", lambda *_: 0)
    monkeypatch.setattr(cleanup_cmd, "ServiceDataScanner", SlowScanner)
    monkeypatch.setattr(cleanup_cmd, "find_stale_release_caches", lambda: ([], []))
    monkeypatch.setattr(cleanup_cmd, "docker_prune_dangling", lambda **_: TierResult("docker-dangling"))
    monkeypatch.setattr(
        cleanup_cmd,
        "docker_remove_unused_old_images",
        lambda **_: TierResult("docker-unused-images"),
    )
    monkeypatch.setattr(space, "_scan_tmp", lambda **kwargs: [])
    monkeypatch.setattr(state_retention, "scan_state_retention", lambda *_a, **_k: [])
    monkeypatch.setattr(state_retention, "scan_stale_state_stores", lambda *_a, **_k: [])
    monkeypatch.setattr(
        space,
        "_scan_unused_projects",
        lambda **kwargs: project_calls.append(kwargs) or [],
    )
    monkeypatch.setattr(cleanup_cmd, "_execute_yes_cleanup", lambda *_a, **_k: None)
    monkeypatch.setattr(cleanup_cmd, "print_privileged_hints", lambda *_: None)

    try:
        started = time.monotonic()
        cleanup_cmd._run_free_target_mode(10, 100, False, False, None)
        elapsed = time.monotonic() - started
    finally:
        release.set()

    output = capsys.readouterr().out
    assert elapsed < 2
    assert "Skanuję bezpieczne cache usług" in output
    assert "przekroczył limit" in output
    assert [call["days"] for call in project_calls] == [7]


def test_syslog_cli_flag_dispatches_cleanup_syslog(monkeypatch):
    seen = []
    monkeypatch.setattr(
        cleanup_cmd,
        "_cleanup_syslog",
        lambda j, d, lst, y: seen.append((j, d, lst, y)),
    )
    res = CliRunner().invoke(cleanup_cmd.cleanup_services, ["--syslog", "--yes"])
    assert res.exit_code == 0, res.output
    assert seen == [(False, False, False, True)]


def test_privileged_ladder_tier_helpers(monkeypatch, tmp_path):
    import fixos.cli._cleanup_free_target as target
    import fixos.cli._cleanup_space as space

    cmds = []

    def fake_run_cmd(cmd, timeout=300):
        cmds.append(cmd)
        if cmd[:3] == ["journalctl", "--disk-usage"]:
            return type("R", (), {"returncode": 0, "stdout": "Archived and active journals take up 1.5G in the file system.", "stderr": ""})()
        if cmd[:3] == ["snap", "get", "system"]:
            return type("R", (), {"returncode": 0, "stdout": "3\n", "stderr": ""})()
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    monkeypatch.setattr(space, "_run_cmd", fake_run_cmd)
    monkeypatch.setattr(
        space,
        "_snap_disabled_revisions",
        lambda: [{"description": "core (rewizja 1)", "note": "v1", "size_bytes": 1, "command": ["sudo", "snap", "remove", "core", "--revision", "1"]}],
    )
    (tmp_path / "syslog.2.gz").write_bytes(b"z" * 16)

    assert target.journal_vacuum_tier(dry_run=False, interactive=False).attempted is True
    assert target.snap_old_tier(dry_run=False, interactive=False).attempted is True
    assert target.syslog_rotations_tier(dry_run=False, interactive=False, log_dir=tmp_path).attempted is True
    assert ["sudo", "-n", "journalctl", "--vacuum-size=500M"] in cmds
    assert ["sudo", "-n", "snap", "set", "system", "refresh.retain=2"] in cmds
    assert ["sudo", "-n", "snap", "remove", "core", "--revision", "1"] in cmds
    assert ["sudo", "-n", "rm", "-f", "--", str(tmp_path / "syslog.2.gz")] in cmds


def test_docker_remove_unused_old_images_reports_skipped_younger_and_local_bytes(monkeypatch):
    import fixos.cli._cleanup_free_target as target

    now_ts = time.time()
    old_ts = time.strftime("%Y-%m-%d %H:%M:%S +0000", time.gmtime(now_ts - 60 * 86400))
    young_ts = time.strftime("%Y-%m-%d %H:%M:%S +0000", time.gmtime(now_ts - 2 * 86400))

    def fake_docker(args, timeout=30):
        if args[:2] == ["ps", "-a"]:
            return True, ""
        if args[:2] == ["images", "--no-trunc"]:
            return True, "\n".join(
                [
                    f"sha256:oldlocal\tlocal/only:v1\t{old_ts}\t2GiB",
                    f"sha256:youngimg\tyoung/unused:latest\t{young_ts}\t5GiB",
                    f"sha256:three\tcompat/three-col:v1\t{young_ts}",
                ]
            )
        if args[:2] == ["image", "inspect"]:
            return True, ""
        raise AssertionError(f"Unexpected docker call: {args}")

    monkeypatch.setattr(target, "docker_call", fake_docker)
    res = target.docker_remove_unused_old_images(min_days=30)

    assert res.attempted is True
    assert "zachowano obrazów istniejących tylko lokalnie: 1 (~2.0 GB)" in res.note
    assert "pominięto młodszych nieużywanych obrazów: 2 (~5.0 GB)" in res.note
    assert "docker system df" in res.note


def test_free_gb_dry_run_bounds_slow_projects_scan(monkeypatch, capsys):
    import threading

    import fixos.cli._cleanup_free_target as target
    import fixos.cli._cleanup_space as space
    import fixos.diagnostics.state_retention as state_retention

    release = threading.Event()

    class EmptyScanner:
        def __init__(self, **_kwargs):
            pass

        def get_cleanup_plan(self, **_kwargs):
            return {"safe_to_cleanup": [], "requires_review": [], "dangerous": []}

    monkeypatch.setattr(target, "DEFAULT_REPORT_SCAN_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(target, "free_bytes", lambda *_: 0)
    monkeypatch.setattr(cleanup_cmd, "ServiceDataScanner", EmptyScanner)
    monkeypatch.setattr(cleanup_cmd, "find_stale_release_caches", lambda: ([], []))
    monkeypatch.setattr(cleanup_cmd, "docker_prune_dangling", lambda **_: TierResult("docker-dangling"))
    monkeypatch.setattr(
        cleanup_cmd,
        "docker_remove_unused_old_images",
        lambda **_: TierResult("docker-unused-images"),
    )
    monkeypatch.setattr(space, "_scan_tmp", lambda **kwargs: [])
    monkeypatch.setattr(state_retention, "scan_state_retention", lambda *_a, **_k: [])
    monkeypatch.setattr(state_retention, "scan_stale_state_stores", lambda *_a, **_k: [])
    monkeypatch.setattr(
        cleanup_cmd,
        "_cleanup_projects_old",
        lambda *_a, **_k: release.wait(timeout=5),
    )
    monkeypatch.setattr(cleanup_cmd, "_execute_yes_cleanup", lambda *_a, **_k: None)
    monkeypatch.setattr(cleanup_cmd, "print_privileged_hints", lambda *_: None)

    try:
        started = time.monotonic()
        cleanup_cmd._run_free_target_mode(25, 100, False, True, None)
        elapsed = time.monotonic() - started
    finally:
        release.set()

    output = capsys.readouterr().out
    assert elapsed < 2
    assert "skan projektów przekroczył limit" in output


# ── Stale-service pins & total wall-clock ladder budget (PLF-44922) ──────


def test_stale_service_pins_roundtrip_and_fail_closed(tmp_path):
    from fixos.core.service_cleanup_usecase import (
        STALE_SERVICE_PIN_SCHEMA,
        StaleServicePinError,
        StaleServicePins,
    )

    store = StaleServicePins(tmp_path / "stale-service-pins.json")
    assert store.list() == []
    record, changed = store.pin("/Subactor-MFA-Broker")
    assert changed is True
    assert record["name"] == "subactor-mfa-broker"
    _, changed_dup = store.pin("subactor-mfa-broker")
    assert changed_dup is False
    assert store.names() == ("subactor-mfa-broker",)
    raw = json.loads((tmp_path / "stale-service-pins.json").read_text(encoding="utf-8"))
    assert raw["schema"] == STALE_SERVICE_PIN_SCHEMA
    assert store.unpin("subactor-mfa-broker") is True
    assert store.unpin("subactor-mfa-broker") is False
    assert store.list() == []

    (tmp_path / "stale-service-pins.json").write_text("{corrupt", encoding="utf-8")
    with pytest.raises(StaleServicePinError):
        store.list()


def test_docker_stale_services_excludes_pinned_and_cli_excluded_containers(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    runner = CliRunner()

    pin_res = runner.invoke(
        cleanup_cmd.cleanup_services,
        ["--pin-service", "subactor-mfa-broker", "--json"],
    )
    assert pin_res.exit_code == 0, pin_res.output
    assert json.loads(pin_res.stdout)["changed"] is True

    list_res = runner.invoke(
        cleanup_cmd.cleanup_services,
        ["--list-service-pins", "--json"],
    )
    assert list_res.exit_code == 0, list_res.output
    assert [row["name"] for row in json.loads(list_res.stdout)["pins"]] == [
        "subactor-mfa-broker"
    ]

    class FakeOptimizer:
        def scan(self, **_kwargs):
            return {
                "candidates": [
                    {"id": "1" * 64, "short_id": "1" * 12, "name": "subactor-mfa-broker"},
                    {"id": "2" * 64, "short_id": "2" * 12, "name": "redis-infra"},
                    {"id": "3" * 64, "short_id": "3" * 12, "name": "old-demo-app"},
                ],
                "docker_exec_helper_count": 0,
            }

    monkeypatch.setattr(cleanup_cmd, "DockerStartupOptimizer", FakeOptimizer)
    scan_res = runner.invoke(
        cleanup_cmd.cleanup_services,
        ["--docker-stale-services", "--exclude-service", "redis-infra", "--json"],
    )
    assert scan_res.exit_code == 0, scan_res.output
    payload = json.loads(scan_res.stdout)
    assert [c["name"] for c in payload["candidates"]] == ["old-demo-app"]
    assert {
        (c["name"], c["protection_reason"]) for c in payload["pinned_services"]
    } == {
        ("subactor-mfa-broker", "pinned"),
        ("redis-infra", "excluded"),
    }

    unpin_res = runner.invoke(
        cleanup_cmd.cleanup_services,
        ["--unpin-service", "subactor-mfa-broker", "--json"],
    )
    assert unpin_res.exit_code == 0, unpin_res.output
    assert json.loads(unpin_res.stdout)["pins"] == []


def test_free_gb_enforces_total_wall_clock_ladder_budget(monkeypatch):
    import fixos.cli._cleanup_free_target as target
    import fixos.cli._cleanup_space as space
    import fixos.diagnostics.state_retention as state_retention

    called = {"service_scan": 0, "projects_scan": 0}

    def slow_tmp(*_a, **_k):
        time.sleep(0.08)

    class SlowScanner:
        def __init__(self, **_kwargs):
            called["service_scan"] += 1

        def get_cleanup_plan(self, **_kwargs):
            time.sleep(5)
            return {"safe_to_cleanup": [], "requires_review": [], "dangerous": []}

    def slow_projects(*_a, **_k):
        called["projects_scan"] += 1
        time.sleep(5)

    monkeypatch.setattr(target, "free_bytes", lambda *_: 0)
    monkeypatch.setattr(cleanup_cmd, "_cleanup_tmp", slow_tmp)
    monkeypatch.setattr(cleanup_cmd, "ServiceDataScanner", SlowScanner)
    monkeypatch.setattr(cleanup_cmd, "_cleanup_projects_old", slow_projects)
    monkeypatch.setattr(cleanup_cmd, "find_stale_release_caches", lambda: ([], []))
    monkeypatch.setattr(cleanup_cmd, "docker_prune_dangling", lambda **_: TierResult("docker-dangling"))
    monkeypatch.setattr(
        cleanup_cmd,
        "docker_remove_unused_old_images",
        lambda **_: TierResult("docker-unused-images"),
    )
    monkeypatch.setattr(space, "_scan_tmp", lambda **kwargs: [])
    monkeypatch.setattr(state_retention, "scan_state_retention", lambda *_a, **_k: [])
    monkeypatch.setattr(state_retention, "scan_stale_state_stores", lambda *_a, **_k: [])
    monkeypatch.setattr(cleanup_cmd, "print_privileged_hints", lambda *_: None)

    started = time.monotonic()
    result = CliRunner().invoke(
        cleanup_cmd.cleanup_services,
        ["--free-gb", "10", "--budget-seconds", "0.05", "--json"],
    )
    elapsed = time.monotonic() - started
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert report["budget_seconds"] == pytest.approx(0.05)
    assert elapsed < 1.0
    assert called == {"service_scan": 0, "projects_scan": 0}
    skipped = [
        tier for tier in report["tiers"]
        if tier["skipped_reason"] and "przekroczono łączny budżet czasu drabiny" in tier["skipped_reason"]
    ]
    assert len(skipped) >= 4


def test_free_gb_clamps_slow_tier_timeout_to_remaining_ladder_budget(monkeypatch):
    import threading

    import fixos.cli._cleanup_free_target as target
    import fixos.cli._cleanup_space as space
    import fixos.diagnostics.state_retention as state_retention

    release = threading.Event()

    class SlowScanner:
        def __init__(self, **_kwargs):
            pass

        def get_cleanup_plan(self, **_kwargs):
            release.wait(timeout=5)
            return {"safe_to_cleanup": [], "requires_review": [], "dangerous": []}

        def get_partial_cleanup_plan(self):
            return None

    monkeypatch.setattr(target, "DEFAULT_SERVICE_SCAN_TIMEOUT_SECONDS", 30.0)
    monkeypatch.setattr(target, "DEFAULT_REPORT_SCAN_TIMEOUT_SECONDS", 30.0)
    monkeypatch.setattr(target, "free_bytes", lambda *_: 0)
    monkeypatch.setattr(cleanup_cmd, "_cleanup_tmp", lambda *_a, **_k: None)
    monkeypatch.setattr(cleanup_cmd, "_cleanup_state_old", lambda *_a, **_k: None)
    monkeypatch.setattr(cleanup_cmd, "ServiceDataScanner", SlowScanner)
    monkeypatch.setattr(cleanup_cmd, "find_stale_release_caches", lambda: ([], []))
    monkeypatch.setattr(cleanup_cmd, "docker_prune_dangling", lambda **_: TierResult("docker-dangling"))
    monkeypatch.setattr(
        cleanup_cmd,
        "docker_remove_unused_old_images",
        lambda **_: TierResult("docker-unused-images"),
    )
    monkeypatch.setattr(space, "_scan_tmp", lambda **kwargs: [])
    monkeypatch.setattr(state_retention, "scan_state_retention", lambda *_a, **_k: [])
    monkeypatch.setattr(state_retention, "scan_stale_state_stores", lambda *_a, **_k: [])
    monkeypatch.setattr(
        cleanup_cmd,
        "_cleanup_projects_old",
        lambda *_a, **_k: release.wait(timeout=5),
    )
    monkeypatch.setattr(cleanup_cmd, "print_privileged_hints", lambda *_: None)

    try:
        started = time.monotonic()
        result = CliRunner().invoke(
            cleanup_cmd.cleanup_services,
            ["--free-gb", "10", "--budget-seconds", "0.08", "--json"],
        )
        elapsed = time.monotonic() - started
    finally:
        release.set()

    assert result.exit_code == 0, result.output
    assert elapsed < 2.0
    report = json.loads(result.stdout)
    by_name = {tier["name"]: tier for tier in report["tiers"]}
    assert by_name["safe-service-caches"]["attempted"] is False
    assert "przekroczy" in (by_name["safe-service-caches"]["skipped_reason"] or "")


@pytest.mark.parametrize("dry_run", [True, False])
def test_docker_ephemeral_images_keep_used_and_named_ones(monkeypatch, dry_run):
    import fixos.cli._cleanup_free_target as target

    calls = []

    def fake_docker(args, timeout=30):
        calls.append(args)
        if args[:1] == ["images"]:
            return True, (
                "sha256:1\tonedev-progress-staged:used\t10MB\n"
                "sha256:2\tonedev-progress-staged:named\t10MB\n"
                "sha256:3\tonedev-progress-staged:abc123\t1GB\n"
                "sha256:4\tforge-native-isolated:approved-v2\t500MB\n"
            )
        return True, ""

    monkeypatch.setattr(target, "docker_call", fake_docker)
    monkeypatch.setattr(
        target,
        "_container_refs",
        lambda _timeout: ({"sha256:1"}, {"--image", "onedev-progress-staged:named"}),
    )
    res = target.docker_remove_ephemeral_unused_images(dry_run=dry_run)
    assert res.attempted is True
    if dry_run:
        assert res.estimated_bytes == 1_000_000_000
        assert "szacunkowo" in res.note and "1 szt." in res.note
    removed = [call for call in calls if call[:1] == ["rmi"]]
    assert removed == ([] if dry_run else [["rmi", "onedev-progress-staged:abc123"]])


def test_docker_ephemeral_images_stay_when_references_are_unknown(monkeypatch):
    import fixos.cli._cleanup_free_target as target

    def unknown(_timeout):
        raise target.ImageRefsUnknown("docker ps failed")

    monkeypatch.setattr(target, "_container_refs", unknown)
    monkeypatch.setattr(target, "docker_call", lambda *_a: pytest.fail("no reference data"))
    res = target.docker_remove_ephemeral_unused_images()
    assert res.attempted is False and res.skipped_reason == "docker ps failed"


def test_docker_old_images_dry_run_reports_estimate_without_rmi(monkeypatch):
    import fixos.cli._cleanup_free_target as target

    old_ts = time.strftime("%Y-%m-%d %H:%M:%S +0000", time.gmtime(time.time() - 90 * 86400))
    calls = []

    def fake_docker(args, timeout=30):
        calls.append(args)
        if args[:2] == ["ps", "-a"]:
            return True, ""
        if args[:2] == ["images", "--no-trunc"]:
            return True, f"sha256:old1\told:1\t{old_ts}\t2GiB\n"
        if args[:2] == ["image", "inspect"]:
            return True, "sha256:old1\t1\n"
        raise AssertionError(f"Unexpected docker call: {args}")

    monkeypatch.setattr(target, "docker_call", fake_docker)
    res = target.docker_remove_unused_old_images(min_days=30, dry_run=True)
    assert res.attempted is True
    assert res.estimated_bytes == 2 * 1024**3
    assert "szacunkowo" in res.note and "1 szt." in res.note
    assert not any(call[:1] == ["rmi"] for call in calls)


def test_free_target_dry_run_reports_docker_estimates(monkeypatch):
    import fixos.cli._cleanup_free_target as target
    import fixos.cli._cleanup_space as space
    from fixos.diagnostics import state_retention

    monkeypatch.setattr(target, "free_bytes", lambda *_: 0)
    monkeypatch.setattr(cleanup_cmd, "find_stale_release_caches", lambda: ([], []))
    monkeypatch.setattr(cleanup_cmd, "print_privileged_hints", lambda *_: None)
    monkeypatch.setattr(cleanup_cmd, "_cleanup_tmp", lambda *_a, **_k: None)
    monkeypatch.setattr(space, "_scan_tmp", lambda **kwargs: [])
    monkeypatch.setattr(state_retention, "scan_state_retention", lambda *_a, **_k: [])
    monkeypatch.setattr(state_retention, "scan_stale_state_stores", lambda *_a, **_k: [])
    monkeypatch.setattr(cleanup_cmd, "_cleanup_projects_old", lambda *_a, **_k: None)
    monkeypatch.setattr(cleanup_cmd, "_cleanup_state_old", lambda *_a, **_k: None)

    class EmptyScanner:
        def __init__(self, **_kwargs):
            pass

        def get_cleanup_plan(self, **_kwargs):
            return {"safe_to_cleanup": [], "requires_review": [], "dangerous": []}

    monkeypatch.setattr(cleanup_cmd, "ServiceDataScanner", EmptyScanner)
    monkeypatch.setattr(cleanup_cmd, "_execute_yes_cleanup", lambda *_a, **_k: None)
    seen = []

    def stub(name, estimate):
        def _fn(*, dry_run=False, timeout=None):
            seen.append((name, dry_run))
            return TierResult(name, note=f"szacunkowo ~{estimate} GB", estimated_bytes=estimate * 1000**3)

        return _fn

    monkeypatch.setattr(cleanup_cmd, "docker_prune_dangling", stub("docker-dangling", 1))
    monkeypatch.setattr(
        cleanup_cmd, "docker_remove_ephemeral_unused_images",
        stub("docker-ephemeral-images", 2),
    )
    monkeypatch.setattr(cleanup_cmd, "docker_buildcache_tier", stub("docker-buildcache", 3))

    def unused_stub(*, min_days=14, dry_run=False):
        seen.append(("docker-unused-images", dry_run))
        return TierResult(
            "docker-unused-images", note="szacunkowo ~4 GB", estimated_bytes=4 * 1000**3
        )

    monkeypatch.setattr(cleanup_cmd, "docker_remove_unused_old_images", unused_stub)

    res = CliRunner().invoke(cleanup_cmd.cleanup_services, ["--free-gb", "10", "--dry-run", "--json"])
    assert res.exit_code == 0, res.output
    report = json.loads(res.stdout)
    tiers = {t["name"]: t for t in report["tiers"]}
    assert seen == [
        ("docker-dangling", True),
        ("docker-ephemeral-images", True),
        ("docker-buildcache", True),
        ("docker-unused-images", True),
    ]
    assert tiers["docker-ephemeral-images"]["estimated_bytes"] == 2 * 1000**3
    assert "szacunkowo" in tiers["docker-ephemeral-images"]["note"]
    assert "pomija efekty Dockera" not in json.dumps(report)


def _builder_scan(*names):
    return {
        "error": None,
        "targets": [
            {
                "kind": "builder",
                "name": name,
                "reclaimable_bytes": size,
                "command": ["docker", "buildx", "prune", "--builder", name, "--all", "--force"],
            }
            for name, size in names
        ]
        + [{"kind": "dangling-images", "name": "obrazy <none>", "total_bytes": 7, "command": ["docker", "x"]}],
    }


def test_docker_buildcache_dry_run_counts_only_builder_caches(monkeypatch):
    import fixos.cli._cleanup_free_target as target
    import fixos.cli._cleanup_space as space

    monkeypatch.setattr(
        space, "_docker_buildcache_scan", lambda: _builder_scan(("arm64", 10**9), ("lost", None))
    )
    monkeypatch.setattr(target, "docker_call", lambda *_a: pytest.fail("dry-run ran docker"))
    res = target.docker_buildcache_tier(dry_run=True)
    assert res.attempted is True and res.estimated_bytes == 10**9
    assert "szacunkowo ~1.00 GB" in res.note and "1 z 2" in res.note


def test_docker_buildcache_explains_a_missing_builder_and_keeps_going(monkeypatch):
    import fixos.cli._cleanup_free_target as target
    import fixos.cli._cleanup_space as space

    monkeypatch.setattr(
        space, "_docker_buildcache_scan", lambda: _builder_scan(("arm64", None), ("main", 5))
    )
    calls = []

    def fake_docker(args, timeout=30):
        calls.append(args)
        if "arm64" in args:
            return False, "No such container: buildx_buildkit_arm640"
        return True, ""

    monkeypatch.setattr(target, "docker_call", fake_docker)
    res = target.docker_buildcache_tier()
    assert res.attempted is True
    assert "docker buildx rm arm64" in res.note and "docker buildx ls" in res.note
    assert [call[:4] for call in calls] == [
        ["buildx", "prune", "--builder", "arm64"],
        ["buildx", "prune", "--builder", "main"],
    ]


def test_docker_buildcache_does_not_start_a_prune_without_time(monkeypatch):
    import fixos.cli._cleanup_free_target as target
    import fixos.cli._cleanup_space as space

    monkeypatch.setattr(space, "_docker_buildcache_scan", lambda: _builder_scan(("main", 5)))
    monkeypatch.setattr(target, "docker_call", lambda *_a: pytest.fail("no time left"))
    res = target.docker_buildcache_tier(timeout=0)
    assert res.attempted is False and "skończył się czas" in res.skipped_reason


@pytest.mark.parametrize(
    ("percent", "days", "tier"),
    [(None, 3, "tmp-stale-3d"), (84, 3, "tmp-stale-3d"), (91, 0.25, "tmp-stale-6h"), (99, 2 / 24, "tmp-stale-2h")],
)
def test_free_target_shortens_tmp_retention_under_inode_pressure(monkeypatch, percent, days, tier):
    seen = []
    monkeypatch.setattr(quick_snapshot, "tmp_inode_pressure_percent", lambda: percent)
    monkeypatch.setattr(cleanup_cmd, "_cleanup_tmp", lambda *_a, **k: seen.append(k["days"]))

    class OnlyFirstTier(Exception):
        pass

    def first_tier(_goal, *, tiers, **_kwargs):
        seen.append(tiers[0]().name)
        raise OnlyFirstTier

    monkeypatch.setattr(cleanup_cmd, "run_free_target_ladder", first_tier)
    with pytest.raises(OnlyFirstTier):
        cleanup_cmd._run_free_target_mode(10, 100, False, True, None)
    assert seen == [days, tier]
