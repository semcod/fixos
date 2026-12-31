"""Images that a container only names survive every Docker image cleanup."""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

import pytest

import fixos.cli._auto_cleanup as auto
import fixos.cli._cleanup_free_target as target
import fixos.cli._cleanup_space as space
from fixos.diagnostics import docker_image_refs as refs
from fixos.diagnostics.service_cleanup import ServiceCleaner

OLD = "2026-01-02 10:00:00 +0100 CET"
NEW = "2999-01-02 10:00:00 +0100 CET"


def image(digit: str) -> str:
    return "sha256:" + digit * 64


GATE, GUEST, LOOSE, SPARE, FRESH = map(image, "abcde")
IMAGES = [
    (GATE, "gate:1", OLD),
    (GUEST, "guest:1", OLD),
    (LOOSE, "<none>:<none>", OLD),
    (SPARE, "spare:1", OLD),
    (SPARE, "spare:2", OLD),
    (FRESH, "fresh:1", NEW),
]


@pytest.fixture
def docker(monkeypatch):
    """Serve one gate container; ``state`` changes what it names."""
    state = SimpleNamespace(cmd=["--image", GUEST], env=["PATH=/bin"], images=IMAGES, fail=None, calls=[])

    def run(argv, **kwargs):
        if kwargs.get("shell"):
            state.calls.append(argv)
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        args = argv[1:]
        state.calls.append(args)
        out = ""
        if args[0] == state.fail:
            return SimpleNamespace(returncode=1, stdout="", stderr="busy")
        if args[0] == "ps":
            out = "f" * 64
        elif args[:2] == ["container", "inspect"]:
            out = "\t".join([GATE, "null", json.dumps(state.cmd), json.dumps(state.env)])
        elif args[0] == "images":
            out = "\n".join("\t".join(row) for row in state.images)
        return SimpleNamespace(returncode=0, stdout=out, stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(auto.shutil, "which", lambda _: "/usr/bin/docker")
    return state


def test_named_image_is_kept_and_the_others_are_named(docker):
    args, kept = refs.image_prune_args(all_unused=True, until_hours=24)
    assert args == ["rmi", LOOSE, "spare:1", "spare:2"]
    assert kept == [GUEST]


@pytest.mark.parametrize(
    ("cmd", "env"),
    [
        ([f"--image={GUEST}"], []),
        (["sh", "-c", f"run '{GUEST}'"], []),
        (["--image", "guest:1"], []),
        ([], [f"GUEST_IMAGE={GUEST}"]),
        ([], ["GUEST_IMAGE=guest:1"]),
        ([f"docker.io/x@{GUEST}"], []),
    ],
)
def test_every_way_to_name_an_image_counts(docker, cmd, env):
    docker.cmd, docker.env = cmd, env
    assert refs.image_prune_args(all_unused=True)[1] == [GUEST]


def test_plain_prune_stays_when_nothing_is_named(docker):
    docker.cmd = ["guest", "spare"]
    assert refs.image_prune_args(all_unused=True, until_hours=24) == (
        ["image", "prune", "-a", "--force", "--filter", "until=24h"],
        [],
    )


def test_dangling_prune_keeps_a_named_image_without_a_tag(docker):
    docker.images = [(GUEST, "<none>:<none>", OLD), *IMAGES[2:]]
    assert refs.image_prune_args() == (["rmi", LOOSE], [GUEST])
    docker.images = docker.images[:1]
    assert refs.image_prune_args() == ([], [GUEST])


@pytest.mark.parametrize("call", ["ps", "container", "images"])
def test_unknown_references_stop_the_cleanup(docker, call):
    docker.fail = call
    with pytest.raises(refs.ImageRefsUnknown):
        refs.image_prune_args(all_unused=True)


def _removals(calls) -> list:
    return [c for c in calls if c[0] == "rmi" or c[:2] == ["image", "prune"]]


@pytest.mark.parametrize(
    "clean",
    [
        target.docker_prune_dangling,
        lambda: auto.cleanup_docker_builder(dry_run=False, yes=True),
        lambda: space._cleanup_docker_buildcache(False, False, False, True),
    ],
)
def test_dangling_callers_keep_the_named_image(docker, monkeypatch, clean):
    docker.images = [(GUEST, "<none>:<none>", OLD), (LOOSE, "<none>:<none>", OLD)]
    monkeypatch.setattr(auto, "cleanup_ephemeral_docker_images", lambda **_: [])
    prune = {"kind": "dangling-images", "name": "x", "count": 2, "total_bytes": 1, "usage_known": True}
    prune["command"] = ["docker", "image", "prune", "--force"]
    monkeypatch.setattr(space, "_docker_buildcache_scan", lambda: {"error": None, "targets": [prune]})
    clean()
    assert _removals(docker.calls) == [["rmi", LOOSE]]
    docker.calls.clear()
    docker.fail = "container"
    clean()
    assert _removals(docker.calls) == []


@pytest.mark.parametrize("name", ["cleanup_docker_unused", "cleanup_docker_old_unused"])
def test_service_cleanup_keeps_the_named_image(docker, name):
    scanner = SimpleNamespace(scan_service=lambda _: [], _get_docker_daemon_usage=lambda **_: None)
    clean = getattr(ServiceCleaner(scanner), name)
    preview, result = clean(dry_run=True), clean()
    command = [c for c in docker.calls if isinstance(c, str)]
    assert command == [result["command"]] == [preview["command"]]
    assert result["command"].startswith(f"docker rmi {LOOSE} spare:1 spare:2")
    assert "image prune" not in result["command"] and "docker builder prune" in result["command"]
    assert result["kept_named_images"] == [GUEST] and result["success"]
    assert result["command"] in preview["output"]

    docker.calls.clear()
    docker.fail = "container"
    failed = clean()
    assert failed["success"] is False and "kontenery" in failed["error"]
    assert not [c for c in docker.calls if isinstance(c, str)]
