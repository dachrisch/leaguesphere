#!/usr/bin/env python3
"""Share Python and Node dependency stores across LeagueSphere worktrees."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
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


def locked_lockfile(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "w")
    fcntl.flock(handle, fcntl.LOCK_EX)
    return handle


def find_uv() -> str:
    found = shutil.which("uv")
    if found:
        return found
    for candidate in (Path.home() / ".local/bin/uv", Path("/root/.local/bin/uv")):
        if candidate.is_file():
            return str(candidate)
    raise SystemExit("uv not found; install uv or add it to PATH")


def ensure_python(root: Path, shared: Path, relink: bool) -> None:
    key = content_hash([root / "pyproject.toml", root / "uv.lock"])
    envdir = shared / "py" / key
    with locked_lockfile(shared / "locks" / f"py-{key}.lock"):
        if not (envdir / "bin" / "python").exists():
            (shared / "py").mkdir(parents=True, exist_ok=True)
            stage_parent = Path(
                tempfile.mkdtemp(prefix=f".py-{key}-", dir=shared / "py")
            )
            stage = stage_parent / "venv"
            try:
                env = {
                    **os.environ,
                    "UV_PROJECT_ENVIRONMENT": str(stage),
                    "UV_LINK_MODE": "hardlink",
                }
                subprocess.run(
                    [
                        find_uv(),
                        "sync",
                        "--frozen",
                        "--extra",
                        "test",
                        "--no-install-project",
                        "--no-progress",
                    ],
                    cwd=root,
                    env=env,
                    check=True,
                )
                if envdir.exists():
                    shutil.rmtree(envdir)
                stage.rename(envdir)
            finally:
                shutil.rmtree(stage_parent, ignore_errors=True)
    link_venv(root, envdir, relink)
    print(f"python: .venv -> {envdir}")


def link_venv(root: Path, envdir: Path, relink: bool) -> None:
    link = root / ".venv"
    if link.is_symlink():
        if link.resolve() == envdir.resolve():
            return
        tmp = root / f".venv.new.{os.getpid()}"
        tmp.unlink(missing_ok=True)
        os.symlink(envdir, tmp)
        os.replace(tmp, link)
        return
    if link.exists():
        if not relink:
            raise SystemExit(
                f"{link} exists and is not a shared link; rerun with --relink"
            )
        if not (link / "pyvenv.cfg").is_file():
            raise SystemExit(f"refusing to delete {link}: not a Python venv")
        old = root / f".venv.old.{os.getpid()}"
        link.rename(old)
        os.symlink(envdir, link)
        shutil.rmtree(old)
        return
    os.symlink(envdir, link)
