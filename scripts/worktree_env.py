#!/usr/bin/env python3
"""Share Python and Node dependency stores across LeagueSphere worktrees."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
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


@contextmanager
def locked_lockfile(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield handle
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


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
            if envdir.exists():
                shutil.rmtree(envdir)
            envdir.parent.mkdir(parents=True, exist_ok=True)
            env = {
                **os.environ,
                "UV_PROJECT_ENVIRONMENT": str(envdir),
                "UV_LINK_MODE": "hardlink",
            }
            try:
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
            except BaseException:
                shutil.rmtree(envdir, ignore_errors=True)
                raise
    link_venv(root, envdir, relink)
    print(f"python: .venv -> {envdir}")


def unique_sibling(path: Path, prefix: str) -> Path:
    index = 0
    while True:
        suffix = f".{os.getpid()}" if index == 0 else f".{os.getpid()}.{index}"
        candidate = path.parent / f"{prefix}{suffix}"
        if not candidate.exists() and not candidate.is_symlink():
            return candidate
        index += 1


def replace_symlink(link: Path, target: Path) -> None:
    tmp = unique_sibling(link, ".venv.new")
    os.symlink(target, tmp)
    try:
        os.replace(tmp, link)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def link_venv(root: Path, envdir: Path, relink: bool) -> None:
    link = root / ".venv"
    if link.is_symlink():
        target = link.resolve()
        if target == envdir.resolve():
            return
        if not relink and not target.is_relative_to(envdir.parent.resolve()):
            raise SystemExit(
                f"{link} points to {target}, outside the shared store; "
                "rerun with --relink"
            )
        replace_symlink(link, envdir)
        return
    if link.exists():
        if not relink:
            raise SystemExit(
                f"{link} exists and is not a shared link; rerun with --relink"
            )
        if not (link / "pyvenv.cfg").is_file():
            raise SystemExit(f"refusing to delete {link}: not a Python venv")
        old = unique_sibling(link, ".venv.old")
        link.rename(old)
        try:
            os.symlink(envdir, link)
        except BaseException:
            old.rename(link)
            raise
        shutil.rmtree(old)
        return
    os.symlink(envdir, link)


def npm_inputs(root: Path, app: Path, deps: dict[str, Path]) -> list[Path]:
    inputs = [root / app / "package.json", root / app / "package-lock.json"]
    npmrc = root / app / ".npmrc"
    if npmrc.is_file():
        inputs.append(npmrc)
    for target in deps.values():
        manifest = target / "package.json"
        if manifest.is_file():
            inputs.append(manifest)
    return inputs


def npm_store_complete(store: Path) -> bool:
    return (
        not store.is_symlink()
        and store.is_dir()
        and (store / ".package-lock.json").is_file()
    )


def ensure_npm(root: Path, shared: Path, app: Path, relink: bool) -> None:
    deps = file_dependencies(root, app)
    key = content_hash(npm_inputs(root, app, deps))
    slug = str(app).replace("/", "__")
    store = shared / "npm" / slug / key / "node_modules"
    with locked_lockfile(shared / "locks" / f"npm-{slug}-{key}.lock"):
        if not npm_store_complete(store):
            if store.is_symlink() or store.is_file():
                store.unlink()
            elif store.exists():
                shutil.rmtree(store)
            build_npm_store(root, app, deps, shared, store)
        link_node_modules(root, app, store, relink)
    print(f"node: {app}/node_modules -> {store}")


def build_npm_store(
    root: Path, app: Path, deps: dict[str, Path], shared: Path, store: Path
) -> None:
    tmp_parent = shared / "tmp"
    tmp_parent.mkdir(parents=True, exist_ok=True)
    tmp_root = Path(tempfile.mkdtemp(prefix="npm-", dir=tmp_parent))
    try:
        stage = tmp_root / app
        stage.mkdir(parents=True)
        shutil.copy2(root / app / "package.json", stage / "package.json")
        shutil.copy2(root / app / "package-lock.json", stage / "package-lock.json")
        npmrc = root / app / ".npmrc"
        if npmrc.is_file():
            shutil.copy2(npmrc, stage / ".npmrc")
        for target in deps.values():
            relative = target.relative_to(root)
            link = tmp_root / relative
            link.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(target, link)
        subprocess.run(
            ["npm", "ci", "--no-audit", "--no-fund", "--prefer-offline"],
            cwd=stage,
            env={**os.environ, "CI": "1"},
            check=True,
        )
        store.parent.mkdir(parents=True, exist_ok=True)
        (stage / "node_modules").rename(store)
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def remove_path(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def shared_npm_root(store: Path) -> Path:
    parents = store.parents
    if len(parents) >= 3 and parents[2].name == "npm":
        return parents[2]
    return store.parent


def materialize_bin(store: Path, tmp: Path, deps: dict[str, Path]) -> None:
    store_bin = store / ".bin"
    bin_dir = tmp / ".bin"
    bin_dir.mkdir()
    store_resolved = store.resolve()
    store_bin_abs = store_resolved / ".bin"
    for entry in sorted(store_bin.iterdir(), key=lambda item: item.name):
        if entry.is_symlink():
            raw_target = os.readlink(entry)
            candidate = Path(os.path.normpath(str(store_bin_abs / raw_target)))
            if candidate.is_relative_to(store_resolved):
                relative = candidate.relative_to(store_resolved)
                parts = relative.parts
                if len(parts) >= 2 and parts[0].startswith("@"):
                    package = "/".join(parts[:2])
                    rest = parts[2:]
                else:
                    package = parts[0] if parts else ""
                    rest = parts[1:]
                if package in deps and rest:
                    os.symlink(
                        Path("..") / package / Path(*rest),
                        bin_dir / entry.name,
                    )
                    continue
        os.symlink(store_bin_abs / entry.name, bin_dir / entry.name)


def populate_node_modules(tmp: Path, store: Path, deps: dict[str, Path]) -> None:
    for entry in sorted(store.iterdir(), key=lambda item: item.name):
        if entry.name == ".bin" and entry.is_dir():
            materialize_bin(store, tmp, deps)
        elif entry.name.startswith("@") and entry.is_dir():
            scope = tmp / entry.name
            scope.mkdir()
            for child in sorted(entry.iterdir()):
                name = f"{entry.name}/{child.name}"
                target = deps.get(name, child)
                os.symlink(target, scope / child.name)
        else:
            target = deps.get(entry.name, entry)
            os.symlink(target, tmp / entry.name)


def link_node_modules(root: Path, app: Path, store: Path, relink: bool) -> None:
    manifest = root / app / "package.json"
    deps = file_dependencies(root, app) if manifest.is_file() else {}
    app_root = root / app
    dest = app_root / "node_modules"
    store_resolved = store.resolve()
    if dest.is_symlink():
        target = dest.resolve()
        npm_root = shared_npm_root(store).resolve()
        if not relink and not (
            target == store_resolved or target.is_relative_to(npm_root)
        ):
            raise SystemExit(
                f"{dest} points to {target}, outside the shared npm store; "
                "rerun with --relink"
            )
    elif dest.exists():
        generated = dest.is_dir() and (dest / LINK_MARKER).is_file()
        if not generated:
            if not relink:
                raise SystemExit(
                    f"{dest} exists and is not shared-linked; rerun with --relink"
                )
            if not (dest / ".package-lock.json").is_file():
                raise SystemExit(f"refusing to delete {dest}: not an npm install")
    old: Path | None = None
    tmp: Path | None = None
    try:
        if dest.exists() or dest.is_symlink():
            old = unique_sibling(dest, ".node_modules.old")
            dest.rename(old)
        tmp = unique_sibling(dest, ".node_modules.new")
        tmp.mkdir()
        populate_node_modules(tmp, store, deps)
        (tmp / LINK_MARKER).write_text(json.dumps({"store": str(store)}) + "\n")
        tmp.rename(dest)
        tmp = None
    except BaseException:
        if tmp is not None and (tmp.exists() or tmp.is_symlink()):
            remove_path(tmp)
        if old is not None and not (dest.exists() or dest.is_symlink()):
            old.rename(dest)
        raise
    if old is not None:
        remove_path(old)


def linked_worktrees(primary: Path) -> list[Path]:
    output = run_git(primary, "worktree", "list", "--porcelain")
    return [
        Path(line.split(" ", 1)[1])
        for line in output.splitlines()
        if line.startswith("worktree ")
    ]


def referenced_stores(primary: Path, shared: Path) -> tuple[set[Path], set[Path]]:
    py_refs: set[Path] = set()
    npm_refs: set[Path] = set()
    for wt in linked_worktrees(primary):
        if not wt.is_dir():
            continue
        venv = wt / ".venv"
        if venv.is_symlink():
            target = venv.resolve()
            if target.is_relative_to(shared / "py"):
                py_refs.add(target)
        try:
            apps = node_apps(wt)
        except Exception:
            apps = []
        for app in apps:
            marker = wt / app / "node_modules" / LINK_MARKER
            if marker.is_file():
                try:
                    store = Path(json.loads(marker.read_text())["store"]).resolve()
                except Exception:
                    continue
                if store.is_relative_to(shared / "npm"):
                    npm_refs.add(store)
    return py_refs, npm_refs


def gc_shared(
    shared: Path, referenced_py: set[Path], referenced_npm: set[Path]
) -> None:
    py_root = shared / "py"
    if py_root.is_dir():
        for path in py_root.iterdir():
            if not path.is_dir() or path.name.startswith("."):
                continue
            if path.resolve() not in referenced_py:
                shutil.rmtree(path)
                print(f"gc: removed {path}")
    npm_root = shared / "npm"
    if npm_root.is_dir():
        for slug in npm_root.iterdir():
            if not slug.is_dir():
                continue
            for hashdir in slug.iterdir():
                if not hashdir.is_dir():
                    continue
                store = hashdir / "node_modules"
                if store.resolve() not in referenced_npm:
                    shutil.rmtree(hashdir)
                    print(f"gc: removed {hashdir}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="worktree path (default: cwd)")
    parser.add_argument("--python", action="store_true", help="only Python env")
    parser.add_argument("--node", action="store_true", help="only Node env")
    parser.add_argument(
        "--app",
        action="append",
        default=[],
        help="limit Node setup to this tracked app dir (repeatable)",
    )
    parser.add_argument(
        "--relink",
        action="store_true",
        help="replace existing .venv/node_modules after checking them",
    )
    parser.add_argument(
        "--gc",
        action="store_true",
        help="delete shared stores no live worktree references",
    )
    args = parser.parse_args(argv)

    requested = Path(args.root).resolve()
    top, primary = worktree_paths(requested)
    shared = shared_root(primary).resolve()

    if args.gc:
        py_refs, npm_refs = referenced_stores(primary, shared)
        gc_shared(shared, py_refs, npm_refs)
        return 0

    if top == primary:
        print("primary checkout: keeping its own .venv/node_modules; nothing to do")
        return 0

    do_python = args.python or not args.node
    do_node = args.node or not args.python
    if do_python:
        ensure_python(top, shared, args.relink)
    if do_node:
        apps = [Path(app) for app in args.app] if args.app else node_apps(top)
        for app in apps:
            ensure_npm(top, shared, app, args.relink)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
