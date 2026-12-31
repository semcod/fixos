"""Prune Docker images without deleting those that a container only names.

A service can start containers from an image that it receives as an argument
(``--image sha256:…``) or in its environment. Between two runs no container uses
that image, so ``docker image prune`` deletes it and the next run fails.
"""

from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime, timedelta, timezone

DEFAULT_TIMEOUT_SECONDS = 60
_CONTAINER_ID = re.compile(r"[0-9a-f]{64}")
_IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}")
_INSPECT = "{{.Image}}\t{{json .Config.Entrypoint}}\t{{json .Config.Cmd}}\t{{json .Config.Env}}"


class ImageRefsUnknown(RuntimeError):
    """Docker did not say which images containers use or name."""


def _docker(args: list[str], timeout: int) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            ["docker", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ImageRefsUnknown(f"docker {args[0]}: {type(exc).__name__}") from exc


def _container_refs(timeout: int) -> tuple[set[str], set[str]]:
    """Return ``(used image IDs, words of commands and environments)``."""
    for _ in range(2):  # A container can vanish between the two calls.
        listed = _docker(["ps", "--all", "--quiet", "--no-trunc"], timeout)
        ids = listed.stdout.split()
        if listed.returncode or not all(map(_CONTAINER_ID.fullmatch, ids)):
            raise ImageRefsUnknown("docker ps failed")
        if not ids:
            return set(), set()
        result = _docker(["container", "inspect", "--format", _INSPECT, *ids], timeout)
        if result.returncode == 0:
            break
    else:
        raise ImageRefsUnknown("docker container inspect failed")
    used: set[str] = set()
    words: set[str] = set()
    try:
        for line in result.stdout.splitlines():
            image, *fields = line.split("\t")
            used.add(image)
            for value in fields:
                for text in json.loads(value) or []:
                    words.update(re.split(r"[\s=,;\"']+", text))
                    words.update(_IMAGE_ID.findall(text))
    except (TypeError, ValueError) as exc:
        raise ImageRefsUnknown("docker container inspect returned bad data") from exc
    return used, words


def _created(value: str) -> datetime | None:
    try:
        return datetime.strptime(" ".join(value.split()[:3]), "%Y-%m-%d %H:%M:%S %z")
    except ValueError:
        return None


def image_prune_args(
    *,
    all_unused: bool = False,
    until_hours: int | None = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> tuple[list[str], list[str]]:
    """Return ``(docker arguments, kept image IDs)`` for an image prune.

    Without images to keep, the arguments are the usual ``image prune``. Otherwise
    they name each image to remove, without force, so Docker still refuses an image
    that came into use. Empty arguments mean that there is nothing to remove.
    Only ``repo:tag`` names and full IDs count; a bare word such as ``python`` does not.
    """
    prune = ["image", "prune", *(["-a"] if all_unused else []), "--force"]
    if until_hours is not None:
        prune += ["--filter", f"until={until_hours}h"]
    used, words = _container_refs(timeout)
    if not words:
        return prune, []
    listed = _docker(
        ["images", "--no-trunc", "--format", "{{.ID}}\t{{.Repository}}:{{.Tag}}\t{{.CreatedAt}}"],
        timeout,
    )
    if listed.returncode:
        raise ImageRefsUnknown("docker images failed")
    names: dict[str, list[str]] = {}
    created: dict[str, datetime | None] = {}
    for line in listed.stdout.splitlines():
        image, name, date = line.split("\t")
        names.setdefault(image, []).extend([] if "<none>" in name else [name])
        created[image] = _created(date)
    limit = datetime.now(timezone.utc) - timedelta(hours=until_hours or 0)
    remove: list[str] = []
    kept: list[str] = []
    for image, tags in names.items():
        date = created[image]
        if image in used or (tags and not all_unused):
            continue
        if until_hours is not None and (date is None or date > limit):
            continue
        if image in words or words.intersection(tags):
            kept.append(image)
        else:
            remove.extend(tags or [image])
    if not kept:
        return prune, []
    return (["rmi", *remove] if remove else []), kept
