#!/usr/bin/env python3
"""Share Python and Node dependency stores across LeagueSphere worktrees."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

LINK_MARKER = ".leaguesphere-shared"


def run_git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def worktree_paths(root: Path) -> tuple[Path, Path]:
    """Return (this checkout root, primary checkout root) for a git worktree."""
    top = Path(run_git(root, "rev-parse", "--show-toplevel")).resolve()
    common = Path(
        run_git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    )
    primary = common.parent if common.name == ".git" else common
    return top, primary


def shared_root(primary: Path) -> Path:
    override = os.environ.get("LEAGUESPHERE_SHARED_ENV")
    if override:
        return Path(override).expanduser().resolve()
    return primary.parent / ".leaguesphere-shared"


def content_hash(paths: list[Path]) -> str:
    """Stable short hash of file names and bytes; order-sensitive."""
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.name.encode() + b"\0")
        digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()[:16]


def file_dependencies(root: Path, app: Path) -> dict[str, Path]:
    manifest = json.loads((root / app / "package.json").read_text())
    deps: dict[str, Path] = {}
    for section in ("dependencies", "devDependencies", "optionalDependencies"):
        for name, spec in manifest.get(section, {}).items():
            if isinstance(spec, str) and spec.startswith("file:"):
                deps[name] = (root / app / spec[len("file:") :]).resolve()
    return deps


def node_apps(root: Path) -> list[Path]:
    """Nested tracked Node project dirs that carry a package-lock.json.

    Root-level projects are intentionally excluded.
    """
    raw = run_git(root, "ls-files", "-z", "--", "*/package.json").split("\0")
    apps = []
    for entry in raw:
        if not entry:
            continue
        app = Path(entry).parent
        if (root / app / "package-lock.json").is_file():
            apps.append(app)
    return sorted(apps)
