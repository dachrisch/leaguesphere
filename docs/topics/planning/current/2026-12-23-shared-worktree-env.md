# Shared Worktree Environment Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Stop linked LeagueSphere worktrees from each owning a full `.venv`
and `node_modules`; share lockfile-keyed dependency stores behind lightweight
links so new worktrees only cost source code and a few symlinks.

**Architecture:** A stdlib-only helper `scripts/worktree_env.py` computes a
content hash from `pyproject.toml` + `uv.lock` and stores one Python venv per
hash under `<primary-parent>/.leaguesphere-shared/py/<hash>` (built with
`uv sync --frozen --extra test --no-install-project` so the project stays
editable-free). Every worktree gets `.venv` symlinked to that store and
`<app>/node_modules` as a tiny symlink farm over a shared
`npm/<app>/<hash>/node_modules` store built in a staging sandbox; `file:`
monorepo deps (`ls-client`, `ls-i18n`) point at the worktree's own
`packages/`, not the primary checkout. Builds are serialized with `flock`;
Python envs are built directly in their final store directory under a per-hash
lock (with partial dirs removed on failure so absolute shebangs and `activate`
paths stay valid), while npm stores are staged in temp dirs and renamed into
place; existing real env directories are only removed with `--relink` after
checking they are generated env dirs.
Docs, agent skills and `hive-room` are updated to run the helper, and codey is
migrated/cleaned once. The primary checkout keeps its conventional `.venv`
and `node_modules` — the helper is a no-op there.

**Tech Stack:** Python 3 stdlib (`argparse`, `hashlib`, `fcntl`, `subprocess`,
`tempfile`, `pathlib`), `git`, `uv` 0.13.9, Node/npm 26/12, pytest (stdlib-only
tests under `scripts/tests/`). No new third-party dependency.

---

## Context and constraints

Measured on `codey.hel.xyz` on 2026-12-23 (inside `opencode.web`, `/root/dev`
is the `codey_dev_checkouts` volume):

- `worktrees/rooms/leaguesphere/.worktrees` = 15.6G: 16 `.venv` copies (4.8G)
  + 39 `node_modules` copies (9.2G), only ~1.6G source.
- `worktrees/rooms/leaguesphere/.tmp` = 5.7G: 2 `.venv` (602M) + 15
  `node_modules` (3.7G).
- `dachrisch/leaguesphere/.worktrees` = 1.4G; primary checkout = 3.2G.
- Only one helper is needed; `hive_worktree_create` does not help here:
  `managed_worktrees` is empty, the mounts are read-only in `hive.hive`, and
  `leaguesphere` has no root `package.json` (so SuperHive reports `notNode`).

Rules:

- Run commands **inside the opencode container** (`/root/dev/...`). Running on
  the host path `/var/lib/docker/...` would write host-only symlink targets.
- Never run `uv sync` / `npm ci` inside a linked worktree after this change;
  it would fight the shared link. Use `scripts/worktree_env.py`.
- Primary checkout stays as-is (`uv sync` still works there).
- `--relink` is the only path that deletes a worktree's existing `.venv` or
  `node_modules`; it checks the directory is a generated venv / npm install
  first and refuses anything else.
- Shared root: `$LEAGUESPHERE_SHARED_ENV` if set, else
  `<parent of primary checkout>/.leaguesphere-shared`
  (codey: `/root/dev/dachrisch/.leaguesphere-shared`).

---

### Task 1: Core helper — paths, hashing, app discovery

**Files:**
- Create: `scripts/worktree_env.py`
- Create: `scripts/tests/test_worktree_env.py`

**Step 1: Write the failing tests**

`scripts/tests/test_worktree_env.py`:

```python
"""Unit tests for scripts/worktree_env.py (stdlib-only, no DB needed)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "worktree_env.py"


def load_module():
    spec = importlib.util.spec_from_file_location("worktree_env", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_shared_root_honours_env(monkeypatch, tmp_path):
    module = load_module()
    monkeypatch.setenv("LEAGUESPHERE_SHARED_ENV", str(tmp_path / "shared"))
    assert module.shared_root(tmp_path / "primary") == tmp_path / "shared"


def test_shared_root_defaults_beside_primary(tmp_path):
    module = load_module()
    primary = tmp_path / "dachrisch" / "leaguesphere"
    assert module.shared_root(primary) == primary.parent / ".leaguesphere-shared"


def test_content_hash_changes_with_lockfile(tmp_path):
    module = load_module()
    a = tmp_path / "pyproject.toml"
    b = tmp_path / "uv.lock"
    a.write_text("project")
    b.write_text("lock-v1")
    h1 = module.content_hash([a, b])
    b.write_text("lock-v2")
    h2 = module.content_hash([a, b])
    assert h1 != h2
    assert len(h1) == 16


def test_file_dependencies_resolve_from_worktree(tmp_path):
    module = load_module()
    app = tmp_path / "liveticker"
    app.mkdir()
    (app / "package.json").write_text(
        json.dumps(
            {
                "dependencies": {"ls-client": "file:../packages/ls-client"},
                "devDependencies": {"vitest": "^5"},
            }
        )
    )
    (tmp_path / "packages" / "ls-client").mkdir(parents=True)
    deps = module.file_dependencies(tmp_path, Path("liveticker"))
    assert deps == {"ls-client": (tmp_path / "packages" / "ls-client").resolve()}
```

**Step 2: Run tests to verify they fail**

Run:
```bash
.venv/bin/python -m pytest scripts/tests/test_worktree_env.py -q
```
Expected: FAIL — `FileNotFoundError` for `scripts/worktree_env.py`.

**Step 3: Write the minimal helper**

`scripts/worktree_env.py`:

```python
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
    return subprocess.check_output(
        ["git", "-C", str(root), *args], text=True
    ).strip()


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
    return Path(override) if override else primary.parent / ".leaguesphere-shared"


def content_hash(paths: list[Path]) -> str:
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
    """Tracked Node project dirs that carry a package-lock.json."""
    raw = run_git(root, "ls-files", "-z", "--", "*/package.json").split("\0")
    apps = []
    for entry in raw:
        if not entry:
            continue
        app = Path(entry).parent
        if (root / app / "package-lock.json").is_file():
            apps.append(app)
    return sorted(apps)
```

**Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest scripts/tests/test_worktree_env.py -q`
Expected: 4 passed.

**Step 5: Commit**

```bash
git add scripts/worktree_env.py scripts/tests/test_worktree_env.py
git commit -m "feat(worktrees): add shared-env helper core"
```

---

### Task 2: Shared Python venv behind `.venv` symlink

**Files:**
- Modify: `scripts/worktree_env.py`
- Modify: `scripts/tests/test_worktree_env.py`

**Step 1: Write failing tests for the linking rules**

Append to `scripts/tests/test_worktree_env.py`:

```python
def test_link_venv_creates_symlink_and_is_idempotent(tmp_path):
    module = load_module()
    root = tmp_path / "wt"
    root.mkdir()
    store = tmp_path / "shared" / "py" / "abc"
    store.mkdir(parents=True)

    module.link_venv(root, store, relink=False)
    assert (root / ".venv").is_symlink()
    assert (root / ".venv").resolve() == store.resolve()

    module.link_venv(root, store, relink=False)  # idempotent
    assert (root / ".venv").resolve() == store.resolve()


def test_link_venv_refuses_real_dir_without_relink(tmp_path):
    module = load_module()
    root = tmp_path / "wt"
    (root / ".venv").mkdir(parents=True)
    (root / ".venv" / "pyvenv.cfg").write_text("home = x\n")
    store = tmp_path / "shared" / "py" / "abc"
    store.mkdir(parents=True)

    try:
        module.link_venv(root, store, relink=False)
    except SystemExit as exc:
        assert "--relink" in str(exc)
    else:
        raise AssertionError("expected refusal")

    module.link_venv(root, store, relink=True)
    assert (root / ".venv").is_symlink()
    assert (root / ".venv").resolve() == store.resolve()


def test_link_venv_refuses_unknown_real_dir_even_with_relink(tmp_path):
    module = load_module()
    root = tmp_path / "wt"
    (root / ".venv").mkdir(parents=True)
    (root / ".venv" / "notes.txt").write_text("keep me")
    store = tmp_path / "shared" / "py" / "abc"
    store.mkdir(parents=True)

    try:
        module.link_venv(root, store, relink=True)
    except SystemExit as exc:
        assert "not a Python venv" in str(exc)
    else:
        raise AssertionError("expected refusal")
    assert (root / ".venv" / "notes.txt").exists()
```

**Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest scripts/tests/test_worktree_env.py -q`
Expected: FAIL — `AttributeError: module 'worktree_env' has no attribute 'link_venv'`.

**Step 3: Implement build + link**

Build the venv directly at `envdir` while holding the per-hash `flock`: remove
any partial store when `bin/python` is absent, run `uv sync` with
`UV_PROJECT_ENVIRONMENT=str(envdir)`, remove `envdir` and re-raise if the sync
fails, and never touch an existing complete store. Link rules: only auto-repoint
symlinks whose resolved target is under `envdir.parent`, otherwise require
`--relink`; real-dir `--relink` uses a unique backup path, restores it if
creating the new symlink fails, and only removes it after the new link exists.

Add to `scripts/worktree_env.py` (imports: `contextmanager` from `contextlib`,
`fcntl`, `shutil`):

```python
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
        suffix = (
            f".{os.getpid()}" if index == 0 else f".{os.getpid()}.{index}"
        )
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
```

The tests also cover fake-`uv` build paths/shebangs/failure cleanup, lockfile
cooperation and non-truncation, external-symlink refusal, old-path collisions
and real-dir relink rollback.

**Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest scripts/tests/test_worktree_env.py -q`
Expected: 21 passed.

**Step 5: Commit**

```bash
git add scripts/worktree_env.py scripts/tests/test_worktree_env.py
git commit -m "feat(worktrees): share lockfile-keyed Python venvs"
```

---

### Task 3: Shared Node store + per-worktree symlink farm

**Files:**
- Modify: `scripts/worktree_env.py`
- Modify: `scripts/tests/test_worktree_env.py`

**Step 1: Write failing tests for linking and local package overrides**

Append to `scripts/tests/test_worktree_env.py`:

```python
def make_fake_npm_store(store):
    (store / "react").mkdir(parents=True)
    (store / "react" / "package.json").write_text("{}")
    (store / "@vitejs" / "plugin-react").mkdir(parents=True)
    (store / "@vitejs" / "plugin-react" / "package.json").write_text("{}")
    (store / ".bin").mkdir()
    (store / "ls-client").symlink_to("../../packages/ls-client")


def test_link_node_modules_overrides_file_deps_from_worktree(tmp_path):
    module = load_module()
    root = tmp_path / "wt"
    app = Path("liveticker")
    (root / app).mkdir(parents=True)
    (root / app / "package.json").write_text(
        json.dumps({"dependencies": {"ls-client": "file:../packages/ls-client"}})
    )
    (root / "packages" / "ls-client").mkdir(parents=True)
    store = tmp_path / "store" / "node_modules"
    make_fake_npm_store(store)

    module.link_node_modules(root, app, store, relink=False)

    dest = root / app / "node_modules"
    assert (dest / "react").is_symlink()
    assert (dest / "react").resolve() == (store / "react").resolve()
    assert (dest / "@vitejs" / "plugin-react").is_symlink()
    assert (dest / "ls-client").is_symlink()
    assert (dest / "ls-client").resolve() == (root / "packages" / "ls-client").resolve()
    assert (dest / module.LINK_MARKER).is_file()

    module.link_node_modules(root, app, store, relink=False)  # idempotent
    assert (dest / "ls-client").resolve() == (root / "packages" / "ls-client").resolve()


def test_link_node_modules_refuses_real_dir_without_relink(tmp_path):
    module = load_module()
    root = tmp_path / "wt"
    app = Path("share")
    dest = root / app / "node_modules"
    (dest / "react").mkdir(parents=True)
    (dest / ".package-lock.json").write_text("{}")
    store = tmp_path / "store" / "node_modules"
    make_fake_npm_store(store)

    try:
        module.link_node_modules(root, app, store, relink=False)
    except SystemExit as exc:
        assert "--relink" in str(exc)
    else:
        raise AssertionError("expected refusal")

    module.link_node_modules(root, app, store, relink=True)
    assert (dest / module.LINK_MARKER).is_file()
```

**Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest scripts/tests/test_worktree_env.py -q`
Expected: FAIL — `link_node_modules` is missing.

**Step 3: Implement store build and link farm**

Add to `scripts/worktree_env.py` (import `tempfile`). Hash inputs include the
app's `package.json`, `package-lock.json`, optional `.npmrc` (copied into the
staging dir), and each local `file:` dependency's `package.json`. A store is
only reused when `node_modules/.package-lock.json` exists (incomplete store
dirs are removed and rebuilt). The per-`(slug, key)` lock covers both the build
and `link_node_modules` so concurrent runs serialize. The link farm materializes
`node_modules/.bin` rather than symlinking the store `.bin`; entries belonging
to `file:` overrides are rewritten to resolve through the worktree override,
while other entries point at the store's `.bin` entry. Linking mirrors
`link_venv`'s swap safety: existing `node_modules` (generated farm, validated
npm install, or a symlink pointing inside the shared npm store) is renamed
aside with `unique_sibling`, the replacement is built in a unique temp dir and
renamed into place, the old entry is restored on failure, temp is cleaned up,
and the old entry is deleted only after success. A symlink pointing outside the
shared npm store requires `--relink`.

```python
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
```

The tests cover linking idempotency and overrides, `.npmrc` staging/hash,
fake-`npm` builds and failure cleanup, store reuse/incompleteness/slugging,
lock scope, materialized `.bin` overrides, scoped overrides, symlink policy,
refusal without `.package-lock.json`, and rollback/temp cleanup on failure.

**Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest scripts/tests/test_worktree_env.py -q`
Expected: 36 passed.

**Step 5: Commit**

```bash
git add scripts/worktree_env.py scripts/tests/test_worktree_env.py
git commit -m "feat(worktrees): share npm stores with per-worktree links"
```

Review hardening was committed separately as
`fix(worktrees): harden shared npm store and relink`.

---

### Task 4: CLI, `--root`, GC, and primary-checkout no-op

**Files:**
- Modify: `scripts/worktree_env.py`
- Modify: `scripts/tests/test_worktree_env.py`

**Step 1: Write failing tests for CLI selection and GC**

Append to `scripts/tests/test_worktree_env.py`:

```python
def test_discover_apps_returns_only_locked_projects(tmp_path):
    module = load_module()
    for app in ("liveticker", "share", "packages/ls-client"):
        (tmp_path / app).mkdir(parents=True)
        (tmp_path / app / "package.json").write_text("{}")
        (tmp_path / app / "package-lock.json").write_text("{}")
    (tmp_path / "hardening").mkdir()
    (tmp_path / "hardening" / "package.json").write_text("{}")
    # direct unit check without git: use the lockfile predicate through node_apps
    # on a fake run_git
    module.run_git = lambda root, *args: "\0".join(
        str(p) for p in [
            Path("liveticker/package.json"),
            Path("share/package.json"),
            Path("packages/ls-client/package.json"),
            Path("hardening/package.json"),
        ]
    )
    assert module.node_apps(tmp_path) == [
        Path("liveticker"),
        Path("packages/ls-client"),
        Path("share"),
    ]


def test_gc_keeps_referenced_stores(tmp_path):
    module = load_module()
    shared = tmp_path / "shared"
    used_py = shared / "py" / "used"
    (used_py / "bin").mkdir(parents=True)
    (used_py / "bin" / "python").write_text("")
    unused_py = shared / "py" / "unused"
    (unused_py / "bin").mkdir(parents=True)
    used_npm = shared / "npm" / "share" / "used" / "node_modules"
    used_npm.mkdir(parents=True)
    (used_npm / module.LINK_MARKER).write_text(
        json.dumps({"store": str(used_npm)}) + "\n"
    )
    unused_npm = shared / "npm" / "share" / "unused" / "node_modules"
    unused_npm.mkdir(parents=True)

    module.gc_shared(shared, referenced_py={used_py.resolve()},
                     referenced_npm={used_npm.resolve()})
    assert used_py.exists()
    assert not unused_py.exists()
    assert used_npm.exists()
    assert not unused_npm.exists()
```

**Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest scripts/tests/test_worktree_env.py -q`
Expected: FAIL — `gc_shared` missing (and `node_apps` list ordering check
needs sorted return — already sorted).

**Step 3: Implement CLI, references collection, and GC**

Add to `scripts/worktree_env.py`:

```python
from pathlib import Path  # already imported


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


def gc_shared(shared: Path, referenced_py: set[Path], referenced_npm: set[Path]) -> None:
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
    parser.add_argument("--app", action="append", default=[],
                        help="limit Node setup to this tracked app dir (repeatable)")
    parser.add_argument("--relink", action="store_true",
                        help="replace existing .venv/node_modules after checking them")
    parser.add_argument("--gc", action="store_true",
                        help="delete shared stores no live worktree references")
    args = parser.parse_args(argv)

    requested = Path(args.root).resolve()
    top, primary = worktree_paths(requested)
    shared = shared_root(primary)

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
```

Note `gc_shared` in the test should not depend on `--root`; the CLI `--gc`
uses the primary from any checkout. Keep simple; remove temp `tmp`/`locks` dirs
manually only if empty (not needed).

**Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest scripts/tests/test_worktree_env.py -q`
Expected: 25 passed.

**Step 5: Commit**

```bash
git add scripts/worktree_env.py scripts/tests/test_worktree_env.py
git commit -m "feat(worktrees): add CLI, root selection and shared-store GC"
```

---

### Task 5: Update repo docs and agent skills

**Files:**
- Modify: `AGENTS.md` (add section after the "Quick Reference" / frontend setup
  block, before "Architecture Overview")
- Modify: `.claude/skills/test-runner.md`
- Modify: `.claude/skills/dev-server.md`
- Modify: `.opencode/skills/add-help-topic/SKILL.md`
- Modify: `docs/topics/guides/setup-guide.md`

**Step 1: Add the worktree rule to `AGENTS.md`**

Insert:

```markdown
### Linked git worktrees: shared Python/Node env

A linked worktree (`git rev-parse --git-dir` != `--git-common-dir`) must not
run `uv sync` or `npm ci`: its dependencies are shared, lockfile-keyed and
linked by the repo helper:

```bash
python3 scripts/worktree_env.py           # after `git worktree add` or lockfile changes
python3 scripts/worktree_env.py --relink  # convert an existing worktree
```

After that use `.venv/bin/python -m pytest ...` / `.venv/bin/python manage.py
...` and the normal `npm --prefix <app> run ...` commands. If a branch changes
`pyproject.toml`/`uv.lock`, run `uv lock` and re-run the helper; if it changes
an app's `package.json`/`package-lock.json`, update the lockfile with
`npm --prefix <app> install --package-lock-only` and re-run the helper.
Shared stores live in `../.leaguesphere-shared` beside the primary checkout;
the primary checkout keeps its own `.venv` and `node_modules` and may still
use `uv sync` / `npm ci`.
```

**Step 2: Update the test/dev skills**

In `.claude/skills/test-runner.md`:
- Keep `uv sync --extra test` only for the primary checkout; add note:
  "In a linked worktree run `python3 scripts/worktree_env.py` instead and use
  `.venv/bin/python -m pytest ...`."
- Replace Quick Reference row `Install deps | uv sync --extra test` with
  `Install deps (primary) | uv sync --extra test` +
  `Shared worktree deps | python3 scripts/worktree_env.py` and change
  `pytest` examples in that skill to `.venv/bin/python -m pytest` (with a note
  that an activated venv makes plain `pytest` work).
- Same pattern in `.claude/skills/dev-server.md` (`python3
  scripts/worktree_env.py`; `.venv/bin/python manage.py ...`).
- In `.opencode/skills/add-help-topic/SKILL.md` keep its existing
  `.venv/bin/python -m pytest` lines and add the shared-env setup sentence
  before them.
- In `docs/topics/guides/setup-guide.md`, add a "Linked worktrees" subsection
  after "Working with Dependencies" with the same two commands and the
  `file:` lockfile note.

**Step 3: Verify no contradictory command remains in worktree instructions**

Run:
```bash
grep -rn "uv sync\|npm ci" AGENTS.md .claude/skills/test-runner.md \
  .claude/skills/dev-server.md .opencode/skills/add-help-topic/SKILL.md \
  docs/topics/guides/setup-guide.md
```
Expected: every occurrence is labeled primary checkout or explicitly contrasted
with the shared-env helper.

**Step 4: Commit**

```bash
git add AGENTS.md .claude/skills/test-runner.md .claude/skills/dev-server.md \
  .opencode/skills/add-help-topic/SKILL.md docs/topics/guides/setup-guide.md
git commit -m "docs(worktrees): document shared env setup"
```

---

### Task 6: Optional infrastructure hook — link hive-room worktrees automatically

**Repo:** `infrastructure/container`

**Files:**
- Modify: `opencode/scripts/hive-room` (`ensureWorktree`/`ensureWorktrees`)
- Test: `opencode/tests/test_hive_room.mjs`

**Step 1: Write the failing test in `test_hive_room.mjs`**

Add a case that creates a temp repo with a fake executable
`scripts/worktree_env.py` that writes a marker file, invokes the helper through
the same `hive-room` path used by `ensureWorktree`, and asserts the marker was
written for a new worktree. Test that a failing helper logs a warning but does
not fail room creation (exit 0).

**Step 2: Add the hook**

In `opencode/scripts/hive-room`, add:

```js
async function prepareSharedEnv(repo, dir) {
  const script = path.join(repo, 'scripts', 'worktree_env.py');
  if (!fs.existsSync(script)) return;
  const res = await run('python3', [script, '--root', dir], {
    cwd: repo,
    allowFail: true,
  });
  if (res.code !== 0) {
    log(`warning: shared-env link failed for ${dir}: ${(res.stderr || res.stdout).trim().split('\n').slice(-1)[0]}`);
  }
}
```

Call `await prepareSharedEnv(repo, dir)` in `ensureWorktree` only when it
creates a new worktree (`created === true`), before returning `true`. Keep
errors non-fatal; never block room creation on helper failure.

**Step 3: Verify and commit**

Run: `node --test opencode/tests/test_hive_room.mjs`
Expected: all passing including the new case.

```bash
git add opencode/scripts/hive-room opencode/tests/test_hive_room.mjs
git commit -m "feat(hive-room): prepare shared env in new worktrees"
```

Deploy this later via the normal Ansible workflow for `opencode.web` (test
first); it is not required for the leaguesphere helper to work.

---

### Task 7: Rollout and cleanup on codey

Do this inside `docker exec opencode.web sh` (or normal opencode terminal);
use container paths only. Do not run this while worktrees have active
tests/installs; `--relink` replaces `.venv` and `node_modules`.

**Step 1: Record baseline**

```bash
du -sh /root/dev/worktrees/rooms/leaguesphere /root/dev/dachrisch/leaguesphere/.worktrees
```

**Step 2: Merge the leaguesphere PR first, then update the primary checkout**

Ensure `/root/dev/dachrisch/leaguesphere/scripts/worktree_env.py` exists and
is on master (via the normal repo workflow, not a hand edit).

**Step 3: Link one active worktree and verify before migrating**

```bash
cd /root/dev/worktrees/rooms/leaguesphere/.worktrees/i18n-5-1-enable-english
python3 /root/dev/dachrisch/leaguesphere/scripts/worktree_env.py --relink
.venv/bin/python -c "import gamedays; print(gamedays.__file__)"   # must be this worktree
.venv/bin/python -m pytest scripts/tests/test_worktree_env.py -q
npm --prefix liveticker run eslint >/dev/null
```

Expected: `.venv` is a symlink into `.leaguesphere-shared/py/<hash>`,
`liveticker/node_modules/ls-client` resolves inside this worktree's
`packages/ls-client`, and disk use for this worktree drops from ~650M to
~source size.

**Step 4: Migrate the remaining linked worktrees**

From the primary checkout, iterate explicit worktree paths from
`git -C /root/dev/dachrisch/leaguesphere worktree list --porcelain`, skipping
the primary and paths already handled:

```bash
python3 /root/dev/dachrisch/leaguesphere/scripts/worktree_env.py --root "$wt" --relink
```

Run for the active worktrees under `/root/dev/worktrees/rooms/` and the
primary's own `.worktrees/`; review `du -sh` after each batch. Follow with GC:

```bash
python3 /root/dev/dachrisch/leaguesphere/scripts/worktree_env.py --gc
```

**Step 5: Clean merged worktrees separately (reclaims the remaining source + duplicate checkouts)**

Only remove worktrees that are clean and whose branch/HEAD is already an
ancestor of `master`; use `git worktree remove` (never `rm -rf`) one at a time.
First list candidates:

```bash
for wt in $(git -C /root/dev/dachrisch/leaguesphere worktree list --porcelain \
  | awk '/^worktree /{print $2}'); do
  [ "$wt" = /root/dev/dachrisch/leaguesphere ] && continue
  [ -d "$wt" ] || continue
  commits=$(git -C "$wt" rev-list --count master..HEAD 2>/dev/null)
  dirty=$(git -C "$wt" status --porcelain 2>/dev/null | wc -l)
  printf '%s commits_behind=%s dirty=%s\n' "$wt" "$commits" "$dirty"
done
```

For candidates with `commits_behind=0` (or detached ancestor) and `dirty=0`,
run `git -C /root/dev/dachrisch/leaguesphere worktree remove "$wt"`, then
`git -C /root/dev/dachrisch/leaguesphere worktree prune` to clear the dead
`/tmp/opencode/review-3265-9bd3397` entry.

**Step 6: Final verification**

```bash
du -sh /root/dev/dachrisch/.leaguesphere-shared \
  /root/dev/worktrees/rooms/leaguesphere \
  /root/dev/dachrisch/leaguesphere/.worktrees
git -C /root/dev/dachrisch/leaguesphere worktree list | wc -l
```

Expected: shared stores are a small number of GB (one per unique lockfile),
not 20G; all active worktrees still pass the Task 7 Step 3 smoke checks; no
worktree has a missing `.venv`/`node_modules` after migration; primary
checkout remains unchanged and its own tests still work.
