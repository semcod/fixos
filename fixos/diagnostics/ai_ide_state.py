"""Read-only inventory of AI IDE state roots.

Cleanup scanners historically measured only a few cache subdirectories, so
large AI IDE state (sessions, workspaces, package caches, shared clients) stayed
invisible even when it dominated the disk. This module classifies each known
root into rebuildable cache paths and user-data paths. It never deletes or
mutates anything; callers decide whether a cache-only action is safe.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .native_scan import measure_tree

CACHE_DIR_NAMES = frozenset(
    {
        "cache",
        "caches",
        "cacheddata",
        "cachedprofilesdata",
        "cachedextensionvsixs",
        "code cache",
        "gpucache",
        "dawncache",
        "grshadercache",
        "shadercache",
        "service worker",
        "logs",
        "log",
        ".tmp",
        "tmp",
    }
)
DATA_DIR_NAMES = frozenset(
    {
        "sessions",
        "packages",
        "attachments",
        "skills",
        "plugins",
        "memories",
        "vendor_imports",
        "generated_images",
        "shared_client",
        "extensions",
        "user",
        "workspacestorage",
        "history",
        "backups",
        "blob_storage",
        "local storage",
        "session storage",
        "webstorage",
    }
)

CACHE_NAMES_BY_ROOT = {
    "codex": ("cache", ".tmp", "log", "logs"),
    "qoder": ("cache", "logs"),
    "cursor": (
        "Cache",
        "CachedData",
        "CachedExtensionVSIXs",
        "CachedProfilesData",
        "Code Cache",
        "GPUCache",
        "DawnCache",
        "GrShaderCache",
        "ShaderCache",
        "Service Worker",
        "logs",
    ),
    "windsurf": ("Cache", "CachedData", "logs", "Code Cache", "GPUCache"),
    "vscode": ("Cache", "CachedData", "CachedExtensionVSIXs", "logs", "Code Cache", "GPUCache"),
    "antigravity": ("cache", "log", "logs", "tmp"),
    "claude": ("cache", "debug", "logs", "tmp"),
}
DATA_NAMES_BY_ROOT = {
    "codex": ("sessions", "packages", "attachments", "skills", "plugins", "memories", "vendor_imports", "generated_images"),
    "qoder": ("shared_client", "extensions", "memories", "canvas", "bin", "extensions-disabled"),
    "cursor": ("User", "workspaceStorage", "History", "Backups", "blob_storage", "Local Storage", "Session Storage"),
    "windsurf": ("User", "workspaceStorage", "History", "memories", "extensions"),
    "vscode": ("User", "workspaceStorage", "History", "Backups", "blob_storage"),
    "antigravity": ("conversations", "brain", "annotations", "implicit", "presence", "builtin", "mcp"),
    "claude": ("projects", "todos", "plans", "plugins"),
}


@dataclass(frozen=True)
class AiIdeStateReport:
    label: str
    root: Path
    total_bytes: int
    cache_bytes: int
    user_data_bytes: int
    cache_paths: tuple[Path, ...]
    user_data_paths: tuple[Path, ...]
    newest_mtime_s: float

    @property
    def risk_level(self) -> str:
        if self.cache_bytes > 0 and not self.user_data_paths:
            return "safe"
        return "review"

    def as_dict(self) -> dict:
        return {
            "label": self.label,
            "root": str(self.root),
            "total_bytes": self.total_bytes,
            "total_mb": round(self.total_bytes / (1024 * 1024), 2),
            "safe_cache_bytes": self.cache_bytes,
            "safe_cache_mb": round(self.cache_bytes / (1024 * 1024), 2),
            "user_data_bytes": self.user_data_bytes,
            "user_data_mb": round(self.user_data_bytes / (1024 * 1024), 2),
            "cache_paths": [str(path) for path in self.cache_paths],
            "user_data_paths": [str(path) for path in self.user_data_paths],
            "newest_mtime_s": self.newest_mtime_s,
            "risk_level": self.risk_level,
            "data_bytes_are_residual": True,
        }


def _home(home: Path | None) -> Path:
    return (home or Path.home()).expanduser()


def _config_home(home: Path, config_home: Path | None) -> Path:
    if config_home is not None:
        return config_home.expanduser()
    raw = os.environ.get("XDG_CONFIG_HOME", "").strip()
    return Path(raw).expanduser() if raw else home / ".config"


def _data_home(home: Path, data_home: Path | None) -> Path:
    if data_home is not None:
        return data_home.expanduser()
    raw = os.environ.get("XDG_DATA_HOME", "").strip()
    return Path(raw).expanduser() if raw else home / ".local" / "share"


def _roots(
    home: Path, config_home: Path, data_home: Path
) -> list[tuple[str, str, Path]]:
    return [
        ("Codex", "codex", home / ".codex"),
        ("Qoder", "qoder", home / ".qoder"),
        ("Qoder config", "qoder", config_home / "qoder"),
        ("Cursor", "cursor", config_home / "Cursor"),
        ("Cursor extensions", "cursor", home / ".cursor" / "extensions"),
        ("Windsurf", "windsurf", config_home / "Windsurf"),
        ("Windsurf runtime", "windsurf", data_home / "codeium" / "windsurf"),
        ("VS Code", "vscode", config_home / "Code"),
        ("VSCodium", "vscode", config_home / "VSCodium"),
        ("Antigravity CLI", "antigravity", home / ".gemini" / "antigravity-cli"),
        ("Antigravity", "antigravity", home / ".gemini" / "antigravity"),
        ("Antigravity IDE", "antigravity", home / ".gemini" / "antigravity-ide"),
        ("Claude", "claude", home / ".claude"),
    ]


def _measure_bytes(path: Path) -> tuple[int, float]:
    try:
        result = measure_tree(path)
    except (OSError, ValueError):
        return 0, 0.0
    return int(result.get("bytes", 0)), float(result.get("mtime_ns", 0)) / 1_000_000_000


def _direct_children(root: Path, names: tuple[str, ...]) -> tuple[Path, ...]:
    found: list[Path] = []
    for name in names:
        candidate = root / name
        if candidate.exists() and not candidate.is_symlink():
            found.append(candidate)
    return tuple(found)


def _dedupe_nested(paths: tuple[Path, ...]) -> tuple[Path, ...]:
    resolved: list[Path] = []
    for path in sorted(paths, key=lambda item: len(item.parts)):
        try:
            real = path.resolve()
        except OSError:
            continue
        if any(real == parent or parent in real.parents for parent in resolved):
            continue
        resolved.append(real)
    return tuple(resolved)


def classify_ai_ide_root(
    root: Path, label: str | None = None, family: str | None = None
) -> AiIdeStateReport | None:
    root = root.expanduser()
    if not root.is_dir() or root.is_symlink():
        return None
    family = family or root.name.casefold().replace(" ", "-")
    cache_names = CACHE_NAMES_BY_ROOT.get(family, tuple(sorted(CACHE_DIR_NAMES)))
    data_names = DATA_NAMES_BY_ROOT.get(family, tuple(sorted(DATA_DIR_NAMES)))
    cache_paths = _dedupe_nested(_direct_children(root, cache_names))
    data_paths = _dedupe_nested(_direct_children(root, data_names))
    total, mtime = _measure_bytes(root)
    cache_bytes = 0
    for path in cache_paths:
        size, _ = _measure_bytes(path)
        cache_bytes += size
    cache_bytes = min(cache_bytes, total)
    data_bytes = max(0, total - cache_bytes)
    return AiIdeStateReport(
        label=label or root.name,
        root=root,
        total_bytes=total,
        cache_bytes=cache_bytes,
        user_data_bytes=data_bytes,
        cache_paths=cache_paths,
        user_data_paths=data_paths,
        newest_mtime_s=mtime,
    )


def scan_ai_ide_state(
    *,
    home: Path | None = None,
    config_home: Path | None = None,
    data_home: Path | None = None,
    threshold_mb: float = 0.0,
) -> list[AiIdeStateReport]:
    base = _home(home)
    config = _config_home(base, config_home)
    data = _data_home(base, data_home)
    threshold = max(0.0, float(threshold_mb)) * 1024 * 1024
    reports: list[AiIdeStateReport] = []
    seen: set[Path] = set()
    for label, family, root in _roots(base, config, data):
        try:
            resolved = root.resolve()
        except OSError:
            continue
        if resolved in seen:
            continue
        seen.add(resolved)
        report = classify_ai_ide_root(root, label=label, family=family)
        if report is not None and report.total_bytes >= threshold:
            reports.append(report)
    reports.sort(key=lambda item: item.total_bytes, reverse=True)
    return reports


def default_ai_ide_roots() -> list[Path]:
    base = _home(None)
    config = _config_home(base, None)
    data = _data_home(base, None)
    return [root for _label, _family, root in _roots(base, config, data)]


def report_for_root(root: Path) -> AiIdeStateReport | None:
    path = root.expanduser()
    base = _home(None)
    for label, family, candidate in _roots(base, _config_home(base, None), _data_home(base, None)):
        try:
            if path.resolve() == candidate.resolve():
                return classify_ai_ide_root(path, label=label, family=family)
        except OSError:
            continue
    return classify_ai_ide_root(path)
