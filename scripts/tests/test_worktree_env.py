"""Unit tests for scripts/worktree_env.py (stdlib-only, no DB needed)."""

from __future__ import annotations

import fcntl
import importlib.util
import json
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "worktree_env.py"


def load_module():
    spec = importlib.util.spec_from_file_location("worktree_env", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def git_worktree(tmp_path):
    primary = tmp_path / "primary"
    primary.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(primary)], check=True)
    subprocess.run(
        ["git", "-C", str(primary), "config", "user.email", "test@example.com"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(primary), "config", "user.name", "Test User"],
        check=True,
    )

    (primary / "app").mkdir()
    (primary / "app" / "package.json").write_text("{}")
    (primary / "app" / "package-lock.json").write_text("{}")

    (primary / "app-no-lock").mkdir()
    (primary / "app-no-lock" / "package.json").write_text("{}")

    (primary / "packages" / "pkg").mkdir(parents=True)
    (primary / "packages" / "pkg" / "package.json").write_text("{}")
    (primary / "packages" / "pkg" / "package-lock.json").write_text("{}")

    (primary / "package.json").write_text("{}")
    (primary / "package-lock.json").write_text("{}")

    subprocess.run(["git", "-C", str(primary), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(primary), "commit", "-q", "-m", "init"], check=True
    )

    untracked = primary / "untracked"
    untracked.mkdir()
    (untracked / "package.json").write_text("{}")
    (untracked / "package-lock.json").write_text("{}")

    linked = tmp_path / "linked"
    subprocess.run(
        [
            "git",
            "-C",
            str(primary),
            "worktree",
            "add",
            "-q",
            "-b",
            "linked",
            str(linked),
        ],
        check=True,
    )
    return primary, linked


def test_shared_root_honours_env(monkeypatch, tmp_path):
    module = load_module()
    monkeypatch.setenv(
        "LEAGUESPHERE_SHARED_ENV", str(tmp_path / "shared" / ".." / "shared")
    )
    assert module.shared_root(tmp_path / "primary") == (tmp_path / "shared").resolve()


def test_shared_root_defaults_beside_primary(monkeypatch, tmp_path):
    module = load_module()
    monkeypatch.delenv("LEAGUESPHERE_SHARED_ENV", raising=False)
    primary = tmp_path / "dachrisch" / "leaguesphere"
    assert module.shared_root(primary) == primary.parent / ".leaguesphere-shared"


def test_content_hash_changes_with_lockfile(tmp_path):
    module = load_module()
    a = tmp_path / "pyproject.toml"
    b = tmp_path / "uv.lock"
    a.write_text("project")
    b.write_text("lock-v1")
    h1 = module.content_hash([a, b])
    assert module.content_hash([a, b]) == h1

    b.write_text("lock-v2")
    h2 = module.content_hash([a, b])
    assert h1 != h2
    assert len(h1) == 16

    a.write_text("project-v2")
    h3 = module.content_hash([a, b])
    assert h3 != h2

    b.write_text("lock-v1")
    assert module.content_hash([b, a]) != module.content_hash([a, b])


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


def test_worktree_paths_resolve_primary_and_linked_roots(git_worktree):
    module = load_module()
    primary, linked = git_worktree
    assert module.worktree_paths(primary) == (primary.resolve(), primary.resolve())
    assert module.worktree_paths(linked) == (linked.resolve(), primary.resolve())


def test_node_apps_returns_nested_tracked_locked_projects(git_worktree):
    module = load_module()
    primary, linked = git_worktree
    expected = [Path("app"), Path("packages/pkg")]
    assert module.node_apps(primary) == expected
    assert module.node_apps(linked) == expected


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


def test_link_venv_auto_repoints_symlink_within_store(tmp_path):
    module = load_module()
    root = tmp_path / "wt"
    root.mkdir()
    old = tmp_path / "shared" / "py" / "old"
    old.mkdir(parents=True)
    store = tmp_path / "shared" / "py" / "new"
    store.mkdir()
    (root / ".venv").symlink_to(old)

    module.link_venv(root, store, relink=False)
    assert (root / ".venv").resolve() == store.resolve()


def test_link_venv_requires_relink_for_external_symlink(tmp_path):
    module = load_module()
    root = tmp_path / "wt"
    root.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (root / ".venv").symlink_to(elsewhere)
    store = tmp_path / "shared" / "py" / "abc"
    store.mkdir(parents=True)

    try:
        module.link_venv(root, store, relink=False)
    except SystemExit as exc:
        assert "--relink" in str(exc)
    else:
        raise AssertionError("expected refusal")
    assert (root / ".venv").resolve() == elsewhere.resolve()

    module.link_venv(root, store, relink=True)
    assert (root / ".venv").resolve() == store.resolve()
    assert elsewhere.is_dir()


def test_link_venv_real_dir_relink_handles_old_path_collision(tmp_path):
    module = load_module()
    root = tmp_path / "wt"
    (root / ".venv").mkdir(parents=True)
    (root / ".venv" / "pyvenv.cfg").write_text("home = x\n")
    collision = root / f".venv.old.{os.getpid()}"
    collision.write_text("occupied")
    store = tmp_path / "shared" / "py" / "abc"
    store.mkdir(parents=True)

    module.link_venv(root, store, relink=True)
    assert (root / ".venv").is_symlink()
    assert (root / ".venv").resolve() == store.resolve()
    assert collision.read_text() == "occupied"


def test_link_venv_restores_real_dir_when_symlink_fails(monkeypatch, tmp_path):
    module = load_module()
    root = tmp_path / "wt"
    (root / ".venv").mkdir(parents=True)
    (root / ".venv" / "pyvenv.cfg").write_text("home = x\n")
    store = tmp_path / "shared" / "py" / "abc"
    store.mkdir(parents=True)

    def failing_symlink(src, dst, *args, **kwargs):
        raise OSError("boom")

    monkeypatch.setattr(module.os, "symlink", failing_symlink)
    try:
        module.link_venv(root, store, relink=True)
    except OSError as exc:
        assert "boom" in str(exc)
    else:
        raise AssertionError("expected failure")
    assert (root / ".venv").is_dir()
    assert not (root / ".venv").is_symlink()
    assert (root / ".venv" / "pyvenv.cfg").read_text() == "home = x\n"
    assert not list(root.glob(".venv.old*"))


FAKE_UV = """#!/bin/sh
printf '%s|%s\\n' "$UV_PROJECT_ENVIRONMENT" "$*" >> "$FAKE_UV_LOG"
envdir="$UV_PROJECT_ENVIRONMENT"
if [ "$FAKE_UV_FAIL" = "1" ]; then
  mkdir -p "$envdir/bin"
  printf partial > "$envdir/bin/partial"
  exit 7
fi
mkdir -p "$envdir/bin"
printf '#!/bin/sh\\nexit 0\\n' > "$envdir/bin/python"
chmod +x "$envdir/bin/python"
printf '#!%s/bin/python\\nprint("ok")\\n' "$envdir" > "$envdir/bin/pytest"
chmod +x "$envdir/bin/pytest"
"""


def install_fake_uv(tmp_path, monkeypatch):
    bin_dir = tmp_path / "fake-bin"
    bin_dir.mkdir()
    uv = bin_dir / "uv"
    uv.write_text(FAKE_UV)
    uv.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return uv


def make_python_project(tmp_path, monkeypatch):
    root = tmp_path / "wt"
    root.mkdir()
    (root / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    (root / "uv.lock").write_text("version = 1\n")
    shared = tmp_path / "shared"
    log = tmp_path / "uv.log"
    monkeypatch.setenv("FAKE_UV_LOG", str(log))
    monkeypatch.delenv("FAKE_UV_FAIL", raising=False)
    install_fake_uv(tmp_path, monkeypatch)
    return root, shared, log


def test_ensure_python_builds_in_place_and_reuses(tmp_path, monkeypatch):
    module = load_module()
    root, shared, log = make_python_project(tmp_path, monkeypatch)

    module.ensure_python(root, shared, relink=False)

    key = module.content_hash([root / "pyproject.toml", root / "uv.lock"])
    envdir = shared / "py" / key
    assert (envdir / "bin" / "python").is_file()
    assert (root / ".venv").is_symlink()
    assert (root / ".venv").resolve() == envdir.resolve()
    lines = log.read_text().splitlines()
    assert len(lines) == 1
    recorded_env, args = lines[0].split("|", 1)
    assert recorded_env == str(envdir)
    assert "sync" in args
    assert "--frozen" in args
    assert "--extra test" in args
    assert "--no-install-project" in args
    assert not list((shared / "py").glob(".py-*"))

    pytest_script = envdir / "bin" / "pytest"
    first_line = pytest_script.read_text().splitlines()[0]
    assert first_line == f"#!{envdir}/bin/python"
    assert Path(first_line[2:]).resolve() == (envdir / "bin" / "python").resolve()

    module.ensure_python(root, shared, relink=False)
    assert len(log.read_text().splitlines()) == 1


def test_ensure_python_keys_store_by_lockfile(tmp_path, monkeypatch):
    module = load_module()
    root, shared, log = make_python_project(tmp_path, monkeypatch)

    module.ensure_python(root, shared, relink=False)
    first_key = module.content_hash([root / "pyproject.toml", root / "uv.lock"])
    first_env = shared / "py" / first_key

    (root / "uv.lock").write_text("version = 2\n")
    module.ensure_python(root, shared, relink=False)
    second_key = module.content_hash([root / "pyproject.toml", root / "uv.lock"])
    second_env = shared / "py" / second_key

    assert first_key != second_key
    assert first_env.is_dir()
    assert second_env.is_dir()
    assert (root / ".venv").resolve() == second_env.resolve()
    assert len(log.read_text().splitlines()) == 2


def test_ensure_python_failure_cleans_partial_store_and_leaves_venv_absent(
    tmp_path, monkeypatch
):
    module = load_module()
    root, shared, log = make_python_project(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_UV_FAIL", "1")

    with pytest.raises(subprocess.CalledProcessError):
        module.ensure_python(root, shared, relink=False)

    key = module.content_hash([root / "pyproject.toml", root / "uv.lock"])
    envdir = shared / "py" / key
    assert not envdir.exists()
    assert not (root / ".venv").exists()
    assert not (root / ".venv").is_symlink()

    monkeypatch.delenv("FAKE_UV_FAIL")
    module.ensure_python(root, shared, relink=False)
    assert (envdir / "bin" / "python").is_file()
    assert (root / ".venv").resolve() == envdir.resolve()


def test_ensure_python_failure_does_not_touch_existing_venv(tmp_path, monkeypatch):
    module = load_module()
    root, shared, log = make_python_project(tmp_path, monkeypatch)
    (root / ".venv").mkdir()
    (root / ".venv" / "sentinel").write_text("keep me")
    monkeypatch.setenv("FAKE_UV_FAIL", "1")

    with pytest.raises(subprocess.CalledProcessError):
        module.ensure_python(root, shared, relink=False)

    assert (root / ".venv").is_dir()
    assert not (root / ".venv").is_symlink()
    assert (root / ".venv" / "sentinel").read_text() == "keep me"


def test_ensure_python_rebuilds_incomplete_store(tmp_path, monkeypatch):
    module = load_module()
    root, shared, log = make_python_project(tmp_path, monkeypatch)
    key = module.content_hash([root / "pyproject.toml", root / "uv.lock"])
    envdir = shared / "py" / key
    (envdir / "bin").mkdir(parents=True)
    (envdir / "bin" / "stale").write_text("old")

    module.ensure_python(root, shared, relink=False)

    assert (envdir / "bin" / "python").is_file()
    assert not (envdir / "bin" / "stale").exists()
    assert len(log.read_text().splitlines()) == 1


def test_find_uv_prefers_path(monkeypatch, tmp_path):
    module = load_module()
    uv = install_fake_uv(tmp_path, monkeypatch)
    assert module.find_uv() == str(uv)


def test_find_uv_errors_when_missing(monkeypatch, tmp_path):
    module = load_module()

    class MissingPath:
        def __init__(self, value):
            self.value = Path(value)

        @classmethod
        def home(cls):
            return cls(tmp_path / "home")

        def __truediv__(self, other):
            return MissingPath(self.value / other)

        def is_file(self):
            return False

    monkeypatch.setattr(module, "Path", MissingPath)
    monkeypatch.setattr(module.shutil, "which", lambda name: None)
    with pytest.raises(SystemExit, match="uv not found"):
        module.find_uv()


def test_locked_lockfile_does_not_truncate_and_releases(tmp_path):
    module = load_module()
    path = tmp_path / "locks" / "py.lock"
    path.parent.mkdir()
    path.write_text("keep\n")

    with module.locked_lockfile(path) as handle:
        assert not handle.closed
        assert path.read_text() == "keep\n"
        other = open(path, "a+")
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            other.close()

    other = open(path, "a+")
    try:
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(other, fcntl.LOCK_UN)
    finally:
        other.close()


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
    assert not list((root / app).glob(".node_modules.old.*"))


def test_npm_inputs_includes_npmrc_only_when_present_and_changes_hash(tmp_path):
    module = load_module()
    root = tmp_path
    app = Path("liveticker")
    (root / app).mkdir(parents=True)
    (root / app / "package.json").write_text("{}")
    (root / app / "package-lock.json").write_text("{}")

    inputs = module.npm_inputs(root, app, {})
    assert inputs == [root / app / "package.json", root / app / "package-lock.json"]
    first_hash = module.content_hash(inputs)

    (root / app / ".npmrc").write_text("legacy-peer-deps=true\n")
    inputs_with_npmrc = module.npm_inputs(root, app, {})
    assert root / app / ".npmrc" in inputs_with_npmrc
    second_hash = module.content_hash(inputs_with_npmrc)
    assert second_hash != first_hash

    (root / app / ".npmrc").write_text("legacy-peer-deps=false\n")
    assert module.content_hash(module.npm_inputs(root, app, {})) != second_hash


FAKE_NPM = """#!/bin/sh
{
  printf 'cwd=%s\\n' "$PWD"
  printf 'args=%s\\n' "$*"
  printf 'CI=%s\\n' "$CI"
  printf 'npmrc=%s\\n' "$(cat .npmrc 2>/dev/null || true)"
  printf 'package=%s\\n' "$(cat package.json)"
  printf 'lock=%s\\n' "$(cat package-lock.json)"
  printf 'dep_link=%s\\n' "$(readlink ../packages/ls-client 2>/dev/null || echo missing)"
} >> "$FAKE_NPM_LOG"
if [ "$FAKE_NPM_FAIL" = "1" ]; then
  mkdir -p node_modules/react
  printf stale > node_modules/react/index.js
  exit 7
fi
mkdir -p node_modules/react node_modules/@vitejs/plugin-react node_modules/.bin node_modules/ls-client
printf '{}' > node_modules/react/package.json
printf '{}' > node_modules/@vitejs/plugin-react/package.json
printf '{}' > node_modules/ls-client/package.json
printf '{}' > node_modules/.package-lock.json
printf 'cli\\n' > node_modules/ls-client/cli.js
printf 'cli\\n' > node_modules/react/cli.js
ln -s ../ls-client/cli.js node_modules/.bin/ls-client
ln -s ../react/cli.js node_modules/.bin/react
"""


def install_fake_npm(tmp_path, monkeypatch):
    bin_dir = tmp_path / "fake-npm-bin"
    bin_dir.mkdir()
    npm = bin_dir / "npm"
    npm.write_text(FAKE_NPM)
    npm.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return npm


def make_node_project(
    tmp_path, monkeypatch, app=Path("liveticker"), deps=None, npmrc=None
):
    root = tmp_path / "wt"
    app_dir = root / app
    app_dir.mkdir(parents=True)
    if deps is None:
        deps = {"ls-client": "file:../packages/ls-client"}
    (app_dir / "package.json").write_text(json.dumps({"dependencies": deps}))
    (app_dir / "package-lock.json").write_text('{"lockfileVersion": 3}')
    if npmrc is not None:
        (app_dir / ".npmrc").write_text(npmrc)
    for spec in deps.values():
        if not spec.startswith("file:"):
            continue
        target = (root / app / spec[len("file:") :]).resolve()
        target.mkdir(parents=True, exist_ok=True)
        if not (target / "package.json").exists():
            (target / "package.json").write_text("{}")
        if not (target / "cli.js").exists():
            (target / "cli.js").write_text("cli\n")
    shared = tmp_path / "shared"
    log = tmp_path / "npm.log"
    monkeypatch.setenv("FAKE_NPM_LOG", str(log))
    monkeypatch.delenv("FAKE_NPM_FAIL", raising=False)
    install_fake_npm(tmp_path, monkeypatch)
    return root, shared, log


def parse_fake_npm_log(log):
    runs = []
    for line in log.read_text().splitlines():
        key, _, value = line.partition("=")
        if key == "cwd":
            runs.append({})
        runs[-1][key] = value
    return runs


def test_ensure_npm_builds_stages_links_and_reuses_store(tmp_path, monkeypatch):
    module = load_module()
    root, shared, log = make_node_project(
        tmp_path, monkeypatch, npmrc="legacy-peer-deps=true\n"
    )
    app = Path("liveticker")

    module.ensure_npm(root, shared, app, relink=False)

    deps = module.file_dependencies(root, app)
    key = module.content_hash(module.npm_inputs(root, app, deps))
    store = shared / "npm" / "liveticker" / key / "node_modules"
    assert (store / "react" / "package.json").is_file()
    assert (store / ".package-lock.json").is_file()
    assert list((shared / "tmp").iterdir()) == []

    runs = parse_fake_npm_log(log)
    assert len(runs) == 1
    run = runs[0]
    stage = Path(run["cwd"])
    assert stage.name == "liveticker"
    assert stage.parent.parent == (shared / "tmp").resolve()
    assert run["args"] == "ci --no-audit --no-fund --prefer-offline"
    assert run["CI"] == "1"
    assert run["npmrc"] == "legacy-peer-deps=true"
    assert json.loads(run["package"]) == {
        "dependencies": {"ls-client": "file:../packages/ls-client"}
    }
    assert run["lock"] == '{"lockfileVersion": 3}'
    assert run["dep_link"] == str((root / "packages" / "ls-client").resolve())

    dest = root / app / "node_modules"
    assert (dest / "react").is_symlink()
    assert (dest / "react").resolve() == (store / "react").resolve()
    assert (dest / ".bin").is_dir()
    assert not (dest / ".bin").is_symlink()
    assert (dest / ".bin" / "ls-client").is_symlink()
    assert os.readlink(dest / ".bin" / "ls-client") == "../ls-client/cli.js"
    assert (dest / ".bin" / "ls-client").resolve() == (
        root / "packages" / "ls-client" / "cli.js"
    ).resolve()
    assert (dest / ".bin" / "react").is_symlink()
    assert (dest / ".bin" / "react").resolve() == (store / "react" / "cli.js").resolve()
    assert (dest / "ls-client").resolve() == (root / "packages" / "ls-client").resolve()
    assert json.loads((dest / module.LINK_MARKER).read_text()) == {"store": str(store)}

    module.ensure_npm(root, shared, app, relink=False)
    assert len(parse_fake_npm_log(log)) == 1

    (root / "packages" / "ls-client" / "package.json").write_text('{"version":"2"}')
    module.ensure_npm(root, shared, app, relink=False)
    assert len(parse_fake_npm_log(log)) == 2
    deps = module.file_dependencies(root, app)
    changed_key = module.content_hash(module.npm_inputs(root, app, deps))
    changed_store = shared / "npm" / "liveticker" / changed_key / "node_modules"
    assert changed_key != key
    assert (changed_store / ".package-lock.json").is_file()
    assert json.loads((dest / module.LINK_MARKER).read_text()) == {
        "store": str(changed_store)
    }
    assert (dest / "ls-client").resolve() == (root / "packages" / "ls-client").resolve()
    assert list((shared / "tmp").iterdir()) == []


def test_ensure_npm_failure_cleans_temp_and_leaves_store_absent(tmp_path, monkeypatch):
    module = load_module()
    root, shared, log = make_node_project(tmp_path, monkeypatch)
    app = Path("liveticker")
    key = module.content_hash(
        module.npm_inputs(root, app, module.file_dependencies(root, app))
    )
    store = shared / "npm" / "liveticker" / key / "node_modules"
    monkeypatch.setenv("FAKE_NPM_FAIL", "1")

    with pytest.raises(subprocess.CalledProcessError):
        module.ensure_npm(root, shared, app, relink=False)

    assert not store.exists()
    assert not (root / app / "node_modules").exists()
    assert list((shared / "tmp").iterdir()) == []

    monkeypatch.delenv("FAKE_NPM_FAIL")
    module.ensure_npm(root, shared, app, relink=False)
    assert (store / ".package-lock.json").is_file()
    assert len(parse_fake_npm_log(log)) == 2


def test_ensure_npm_rebuilds_incomplete_store(tmp_path, monkeypatch):
    module = load_module()
    root, shared, log = make_node_project(tmp_path, monkeypatch)
    app = Path("liveticker")
    key = module.content_hash(
        module.npm_inputs(root, app, module.file_dependencies(root, app))
    )
    store = shared / "npm" / "liveticker" / key / "node_modules"
    (store / "stale").mkdir(parents=True)
    (store / "stale" / "old.txt").write_text("old")

    module.ensure_npm(root, shared, app, relink=False)

    assert len(parse_fake_npm_log(log)) == 1
    assert not (store / "stale").exists()
    assert (store / ".package-lock.json").is_file()
    assert (store / "react").is_dir()


def test_ensure_npm_slug_for_nested_app(tmp_path, monkeypatch):
    module = load_module()
    app = Path("packages/ls-client")
    root, shared, log = make_node_project(tmp_path, monkeypatch, app=app, deps={})

    module.ensure_npm(root, shared, app, relink=False)

    key = module.content_hash(module.npm_inputs(root, app, {}))
    store = shared / "npm" / "packages__ls-client" / key / "node_modules"
    assert (store / ".package-lock.json").is_file()
    dest = root / app / "node_modules"
    assert json.loads((dest / module.LINK_MARKER).read_text()) == {"store": str(store)}
    assert len(parse_fake_npm_log(log)) == 1


def test_ensure_npm_holds_lock_during_linking(tmp_path, monkeypatch):
    module = load_module()
    root, shared, log = make_node_project(tmp_path, monkeypatch)
    app = Path("liveticker")
    key = module.content_hash(
        module.npm_inputs(root, app, module.file_dependencies(root, app))
    )
    lock_file = shared / "locks" / f"npm-liveticker-{key}.lock"
    original = module.link_node_modules
    seen = []

    def wrapped(root_arg, app_arg, store_arg, relink_arg):
        with open(lock_file, "a+") as handle:
            with pytest.raises(BlockingIOError):
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        seen.append(True)
        return original(root_arg, app_arg, store_arg, relink_arg)

    monkeypatch.setattr(module, "link_node_modules", wrapped)
    module.ensure_npm(root, shared, app, relink=False)
    assert seen == [True]


def test_link_node_modules_materializes_bin_with_file_dep_override(tmp_path):
    module = load_module()
    root = tmp_path / "wt"
    app = Path("liveticker")
    (root / app).mkdir(parents=True)
    (root / app / "package.json").write_text(
        json.dumps({"dependencies": {"lp": "file:../packages/lp"}})
    )
    (root / "packages" / "lp").mkdir(parents=True)
    (root / "packages" / "lp" / "cli.js").write_text("worktree\n")
    store = tmp_path / "store" / "node_modules"
    (store / "lp").mkdir(parents=True)
    (store / "lp" / "cli.js").write_text("stale\n")
    (store / "react").mkdir(parents=True)
    (store / "react" / "cli.js").write_text("react\n")
    (store / ".bin").mkdir()
    (store / ".bin" / "lp").symlink_to("../lp/cli.js")
    (store / ".bin" / "react").symlink_to("../react/cli.js")
    (store / ".package-lock.json").write_text("{}")

    module.link_node_modules(root, app, store, relink=False)

    dest = root / app / "node_modules"
    assert (dest / ".bin").is_dir()
    assert not (dest / ".bin").is_symlink()
    assert (dest / ".bin" / "lp").is_symlink()
    assert os.readlink(dest / ".bin" / "lp") == "../lp/cli.js"
    assert (dest / ".bin" / "lp").resolve() == (
        root / "packages" / "lp" / "cli.js"
    ).resolve()
    assert (dest / ".bin" / "react").is_symlink()
    assert Path(os.readlink(dest / ".bin" / "react")) == (
        store.resolve() / ".bin" / "react"
    )
    assert (dest / ".bin" / "react").resolve() == (store / "react" / "cli.js").resolve()


def test_link_node_modules_resolves_scoped_file_dep_override(tmp_path):
    module = load_module()
    root = tmp_path / "wt"
    app = Path("share")
    (root / app).mkdir(parents=True)
    (root / app / "package.json").write_text(
        json.dumps({"dependencies": {"@acme/ls-client": "file:../packages/ls-client"}})
    )
    (root / "packages" / "ls-client").mkdir(parents=True)
    store = tmp_path / "store" / "node_modules"
    (store / "@acme" / "ls-client").mkdir(parents=True)
    (store / "@acme" / "ls-client" / "package.json").write_text("{}")

    module.link_node_modules(root, app, store, relink=False)

    dest = root / app / "node_modules"
    assert (dest / "@acme").is_dir()
    assert not (dest / "@acme").is_symlink()
    assert (dest / "@acme" / "ls-client").is_symlink()
    assert (dest / "@acme" / "ls-client").resolve() == (
        root / "packages" / "ls-client"
    ).resolve()


def test_link_node_modules_refuses_unknown_real_dir_even_with_relink(tmp_path):
    module = load_module()
    root = tmp_path / "wt"
    app = Path("share")
    dest = root / app / "node_modules"
    (dest / "react").mkdir(parents=True)
    (dest / "notes.txt").write_text("keep me")
    store = tmp_path / "store" / "node_modules"
    make_fake_npm_store(store)

    with pytest.raises(SystemExit, match="not an npm install"):
        module.link_node_modules(root, app, store, relink=True)
    assert (dest / "notes.txt").read_text() == "keep me"


def test_link_node_modules_replaces_symlink_inside_shared_npm_store(tmp_path):
    module = load_module()
    shared = tmp_path / "shared"
    store = shared / "npm" / "share" / "key" / "node_modules"
    make_fake_npm_store(store)
    old_store = shared / "npm" / "share" / "old" / "node_modules"
    old_store.mkdir(parents=True)
    root = tmp_path / "wt"

    for name, target in (("same", store), ("old", old_store)):
        app = Path(name)
        (root / app).mkdir(parents=True)
        (root / app / "package.json").write_text("{}")
        dest = root / app / "node_modules"
        dest.symlink_to(target)

        module.link_node_modules(root, app, store, relink=False)

        assert not dest.is_symlink()
        assert (dest / module.LINK_MARKER).is_file()
        assert (dest / "react").resolve() == (store / "react").resolve()


def test_link_node_modules_requires_relink_for_external_symlink(tmp_path):
    module = load_module()
    root = tmp_path / "wt"
    app = Path("share")
    (root / app).mkdir(parents=True)
    (root / app / "package.json").write_text("{}")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    dest = root / app / "node_modules"
    dest.symlink_to(elsewhere)
    shared = tmp_path / "shared"
    store = shared / "npm" / "share" / "key" / "node_modules"
    make_fake_npm_store(store)

    try:
        module.link_node_modules(root, app, store, relink=False)
    except SystemExit as exc:
        assert "--relink" in str(exc)
        assert "outside the shared npm store" in str(exc)
    else:
        raise AssertionError("expected refusal")
    assert dest.is_symlink()
    assert dest.resolve() == elsewhere.resolve()

    module.link_node_modules(root, app, store, relink=True)
    assert not dest.is_symlink()
    assert (dest / module.LINK_MARKER).is_file()
    assert elsewhere.is_dir()


def test_link_node_modules_rolls_back_on_build_failure_and_cleans_tmp(
    tmp_path, monkeypatch
):
    module = load_module()
    root = tmp_path / "wt"
    app = Path("liveticker")
    dest = root / app / "node_modules"
    (dest / "react").mkdir(parents=True)
    (dest / "keep.txt").write_text("old")
    (dest / module.LINK_MARKER).write_text("{}")
    (root / app / "package.json").write_text("{}")
    store = tmp_path / "store" / "node_modules"
    make_fake_npm_store(store)
    stale = root / app / f".node_modules.new.{os.getpid()}"
    stale.write_text("stale")

    def failing_symlink(src, dst, *args, **kwargs):
        raise OSError("boom")

    monkeypatch.setattr(module.os, "symlink", failing_symlink)
    with pytest.raises(OSError, match="boom"):
        module.link_node_modules(root, app, store, relink=False)

    assert (dest / "keep.txt").read_text() == "old"
    assert (dest / module.LINK_MARKER).read_text() == "{}"
    assert stale.read_text() == "stale"
    assert not list((root / app).glob(".node_modules.old.*"))
    assert not list((root / app).glob(".node_modules.new.*.1"))


def test_link_node_modules_rolls_back_when_swap_fails(tmp_path, monkeypatch):
    module = load_module()
    root = tmp_path / "wt"
    app = Path("liveticker")
    dest = root / app / "node_modules"
    (dest / "react").mkdir(parents=True)
    (dest / "keep.txt").write_text("old")
    (dest / module.LINK_MARKER).write_text("{}")
    (root / app / "package.json").write_text("{}")
    store = tmp_path / "store" / "node_modules"
    make_fake_npm_store(store)
    original_rename = Path.rename

    def failing_rename(self, target):
        if self.name.startswith(".node_modules.new") and Path(target) == dest:
            raise OSError("swap failed")
        return original_rename(self, target)

    monkeypatch.setattr(Path, "rename", failing_rename)
    with pytest.raises(OSError, match="swap failed"):
        module.link_node_modules(root, app, store, relink=False)

    assert (dest / "keep.txt").read_text() == "old"
    assert (dest / module.LINK_MARKER).read_text() == "{}"
    assert not list((root / app).glob(".node_modules.new.*"))
    assert not list((root / app).glob(".node_modules.old.*"))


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
        str(p)
        for p in [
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

    module.gc_shared(
        shared,
        referenced_py={used_py.resolve()},
        referenced_npm={used_npm.resolve()},
    )
    assert used_py.exists()
    assert not unused_py.exists()
    assert used_npm.exists()
    assert not unused_npm.exists()


def test_ensure_python_holds_lock_during_linking(tmp_path, monkeypatch):
    module = load_module()
    root, shared, log = make_python_project(tmp_path, monkeypatch)
    key = module.content_hash([root / "pyproject.toml", root / "uv.lock"])
    lock_file = shared / "locks" / f"py-{key}.lock"
    original = module.link_venv
    seen = []

    def wrapped(root_arg, envdir_arg, relink_arg):
        with open(lock_file, "a+") as handle:
            with pytest.raises(BlockingIOError):
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        seen.append(True)
        return original(root_arg, envdir_arg, relink_arg)

    monkeypatch.setattr(module, "link_venv", wrapped)
    module.ensure_python(root, shared, relink=False)
    assert seen == [True]


def test_main_primary_checkout_is_noop(monkeypatch, capsys, git_worktree):
    module = load_module()
    primary, _ = git_worktree
    calls = []
    monkeypatch.setattr(
        module, "ensure_python", lambda *args, **kwargs: calls.append(("py", args))
    )
    monkeypatch.setattr(
        module, "ensure_npm", lambda *args, **kwargs: calls.append(("npm", args))
    )

    assert module.main(["--root", str(primary)]) == 0
    assert calls == []
    out = capsys.readouterr().out
    assert "primary checkout" in out
    assert "nothing to do" in out


def test_referenced_stores_collects_python_and_npm_references(git_worktree, tmp_path):
    module = load_module()
    primary, linked = git_worktree
    shared = tmp_path / "shared"
    py_store = shared / "py" / "key1"
    (py_store / "bin").mkdir(parents=True)
    (linked / ".venv").symlink_to(py_store)

    npm_store = shared / "npm" / "app" / "key2" / "node_modules"
    npm_store.mkdir(parents=True)
    marker_dir = linked / "app" / "node_modules"
    marker_dir.mkdir()
    (marker_dir / module.LINK_MARKER).write_text(
        json.dumps({"store": str(npm_store)}) + "\n"
    )

    py_refs, npm_refs = module.referenced_stores(primary, shared / ".." / "shared")
    assert py_refs == {py_store.resolve()}
    assert npm_refs == {npm_store.resolve()}


def test_referenced_stores_fails_on_corrupt_marker(git_worktree, tmp_path):
    module = load_module()
    primary, linked = git_worktree
    marker_dir = linked / "app" / "node_modules"
    marker_dir.mkdir()
    (marker_dir / module.LINK_MARKER).write_text("not json")

    with pytest.raises(RuntimeError, match="marker"):
        module.referenced_stores(primary, tmp_path / "shared")


def test_referenced_stores_fails_on_node_apps_error(
    monkeypatch, git_worktree, tmp_path
):
    module = load_module()
    primary, _ = git_worktree

    def failing_node_apps(root):
        raise OSError("ls-files exploded")

    monkeypatch.setattr(module, "node_apps", failing_node_apps)
    with pytest.raises(RuntimeError, match="Node apps"):
        module.referenced_stores(primary, tmp_path / "shared")


def test_main_gc_removes_unreferenced_keeps_referenced(
    monkeypatch, git_worktree, tmp_path
):
    module = load_module()
    primary, linked = git_worktree
    shared = tmp_path / "shared"
    monkeypatch.setenv("LEAGUESPHERE_SHARED_ENV", str(shared))

    used_py = shared / "py" / "used"
    (used_py / "bin").mkdir(parents=True)
    (linked / ".venv").symlink_to(used_py)
    unused_py = shared / "py" / "unused"
    (unused_py / "bin").mkdir(parents=True)

    used_npm = shared / "npm" / "app" / "used" / "node_modules"
    used_npm.mkdir(parents=True)
    marker_dir = linked / "app" / "node_modules"
    marker_dir.mkdir()
    (marker_dir / module.LINK_MARKER).write_text(
        json.dumps({"store": str(used_npm)}) + "\n"
    )
    unused_npm = shared / "npm" / "app" / "unused"
    (unused_npm / "node_modules").mkdir(parents=True)

    assert module.main(["--gc", "--root", str(primary)]) == 0
    assert used_py.exists()
    assert not unused_py.exists()
    assert used_npm.exists()
    assert not unused_npm.exists()


def test_main_gc_fails_closed_on_collection_error(
    monkeypatch, capsys, git_worktree, tmp_path
):
    module = load_module()
    primary, _ = git_worktree
    shared = tmp_path / "shared"
    monkeypatch.setenv("LEAGUESPHERE_SHARED_ENV", str(shared))
    unused_py = shared / "py" / "unused"
    (unused_py / "bin").mkdir(parents=True)

    def failing_node_apps(root):
        raise OSError("ls-files exploded")

    monkeypatch.setattr(module, "node_apps", failing_node_apps)
    assert module.main(["--gc", "--root", str(primary)]) != 0
    assert unused_py.exists()
    stderr = capsys.readouterr().err
    assert stderr.startswith("error:")
    assert "Node apps" in stderr


def test_main_gc_fails_closed_on_corrupt_marker(
    monkeypatch, capsys, git_worktree, tmp_path
):
    module = load_module()
    primary, linked = git_worktree
    shared = tmp_path / "shared"
    monkeypatch.setenv("LEAGUESPHERE_SHARED_ENV", str(shared))
    unused_py = shared / "py" / "unused"
    (unused_py / "bin").mkdir(parents=True)
    marker_dir = linked / "app" / "node_modules"
    marker_dir.mkdir()
    (marker_dir / module.LINK_MARKER).write_text("not json")

    assert module.main(["--gc", "--root", str(primary)]) != 0
    assert unused_py.exists()
    stderr = capsys.readouterr().err
    assert stderr.startswith("error:")
    assert "marker" in stderr


def test_gc_skips_symlinks_and_hidden_dirs(tmp_path):
    module = load_module()
    shared = tmp_path / "shared"
    outside = tmp_path / "outside"
    (outside / "keep").mkdir(parents=True)
    py_root = shared / "py"
    py_root.mkdir(parents=True)
    (py_root / "link").symlink_to(outside)
    (py_root / ".hidden" / "bin").mkdir(parents=True)
    (py_root / "unused").mkdir()
    npm_root = shared / "npm"
    slug = npm_root / "app"
    (slug / ".hiddenhash").mkdir(parents=True)
    (slug / "linkhash").symlink_to(outside)
    (slug / "unused" / "node_modules").mkdir(parents=True)
    (npm_root / ".hiddenslug" / "key" / "node_modules").mkdir(parents=True)

    module.gc_shared(shared, set(), set())

    assert (outside / "keep").exists()
    assert (py_root / "link").is_symlink()
    assert (py_root / ".hidden").is_dir()
    assert not (py_root / "unused").exists()
    assert (slug / "linkhash").is_symlink()
    assert (slug / ".hiddenhash").is_dir()
    assert not (slug / "unused").exists()
    assert (npm_root / ".hiddenslug").is_dir()


def test_gc_skips_locked_stores_until_released(tmp_path):
    module = load_module()
    shared = tmp_path / "shared"
    py_key = shared / "py" / "keypy"
    (py_key / "bin").mkdir(parents=True)
    npm_hash = shared / "npm" / "app" / "keynpm"
    (npm_hash / "node_modules").mkdir(parents=True)
    locks = shared / "locks"
    locks.mkdir()
    held = []
    for name in ("py-keypy.lock", "npm-app-keynpm.lock"):
        handle = open(locks / name, "a+")
        fcntl.flock(handle, fcntl.LOCK_EX)
        held.append(handle)
    try:
        module.gc_shared(shared, set(), set())
        assert py_key.exists()
        assert npm_hash.exists()
    finally:
        for handle in held:
            fcntl.flock(handle, fcntl.LOCK_UN)
            handle.close()

    module.gc_shared(shared, set(), set())
    assert not py_key.exists()
    assert not npm_hash.exists()


def test_main_selects_python_node_and_app(monkeypatch, git_worktree, tmp_path):
    module = load_module()
    primary, linked = git_worktree
    shared = tmp_path / "shared"
    monkeypatch.setenv("LEAGUESPHERE_SHARED_ENV", str(shared))
    py_calls = []
    npm_calls = []
    monkeypatch.setattr(
        module,
        "ensure_python",
        lambda root, shared_arg, relink: py_calls.append((root, shared_arg, relink)),
    )
    monkeypatch.setattr(
        module,
        "ensure_npm",
        lambda root, shared_arg, app, relink: npm_calls.append(
            (root, shared_arg, app, relink)
        ),
    )

    assert module.main(["--root", str(linked), "--python"]) == 0
    assert py_calls == [(linked.resolve(), shared.resolve(), False)]
    assert npm_calls == []

    py_calls.clear()
    assert module.main(["--root", str(linked), "--node"]) == 0
    assert py_calls == []
    assert [call[2] for call in npm_calls] == [Path("app"), Path("packages/pkg")]
    assert all(
        call[0] == linked.resolve() and call[1] == shared.resolve() and call[3] is False
        for call in npm_calls
    )

    py_calls.clear()
    npm_calls.clear()
    assert module.main(["--root", str(linked), "--app", "packages/pkg"]) == 0
    assert py_calls == [(linked.resolve(), shared.resolve(), False)]
    assert [call[2] for call in npm_calls] == [Path("packages/pkg")]

    py_calls.clear()
    npm_calls.clear()
    assert (
        module.main(
            [
                "--root",
                str(linked),
                "--node",
                "--relink",
                "--app",
                "app",
                "--app",
                "packages/pkg",
            ]
        )
        == 0
    )
    assert py_calls == []
    assert npm_calls == [
        (linked.resolve(), shared.resolve(), Path("app"), True),
        (linked.resolve(), shared.resolve(), Path("packages/pkg"), True),
    ]


@pytest.mark.parametrize(
    "app",
    [
        "/etc",
        "..",
        ".",
        "../outside",
        "./app",
        "app/../app",
        "app-no-lock",
        "packages",
        "missing",
    ],
)
def test_main_rejects_invalid_app(git_worktree, app):
    module = load_module()
    _, linked = git_worktree
    with pytest.raises(SystemExit) as exc:
        module.main(["--root", str(linked), "--app", app])
    assert exc.value.code == 2


def test_main_rejects_app_with_python_only(git_worktree):
    module = load_module()
    _, linked = git_worktree
    with pytest.raises(SystemExit) as exc:
        module.main(["--root", str(linked), "--python", "--app", "app"])
    assert exc.value.code == 2


@pytest.mark.parametrize(
    "extra", [["--python"], ["--node"], ["--app", "app"], ["--relink"]]
)
def test_main_rejects_gc_with_other_flags(git_worktree, extra):
    module = load_module()
    primary, _ = git_worktree
    with pytest.raises(SystemExit) as exc:
        module.main(["--root", str(primary), "--gc", *extra])
    assert exc.value.code == 2


def test_main_root_non_git_dir_returns_friendly_error(tmp_path, capsys):
    module = load_module()
    plain = tmp_path / "plain"
    plain.mkdir()
    for root in (plain, tmp_path / "missing"):
        assert module.main(["--root", str(root)]) == 1
        stderr = capsys.readouterr().err
        assert stderr.startswith("error:")
        assert "Traceback" not in stderr


def test_find_uv_falls_back_to_home_local_bin(monkeypatch, tmp_path):
    module = load_module()
    home = tmp_path / "home"
    uv = home / ".local/bin/uv"
    uv.parent.mkdir(parents=True)
    uv.write_text("#!/bin/sh\n")
    empty_bin = tmp_path / "empty-bin"
    empty_bin.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", str(empty_bin))

    assert module.find_uv() == str(uv)


def test_npm_inputs_skips_missing_dependency_manifest(tmp_path):
    module = load_module()
    root = tmp_path
    app = Path("liveticker")
    (root / app).mkdir(parents=True)
    (root / app / "package.json").write_text("{}")
    (root / app / "package-lock.json").write_text("{}")
    present = root / "packages" / "present"
    present.mkdir(parents=True)
    (present / "package.json").write_text("{}")
    missing = root / "packages" / "missing"
    missing.mkdir(parents=True)

    inputs = module.npm_inputs(root, app, {"present": present, "missing": missing})
    assert inputs == [
        root / app / "package.json",
        root / app / "package-lock.json",
        present / "package.json",
    ]


@pytest.mark.parametrize("kind", ["symlink", "file"])
def test_ensure_npm_replaces_non_directory_store(tmp_path, monkeypatch, kind):
    module = load_module()
    root, shared, log = make_node_project(tmp_path, monkeypatch)
    app = Path("liveticker")
    key = module.content_hash(
        module.npm_inputs(root, app, module.file_dependencies(root, app))
    )
    store = shared / "npm" / "liveticker" / key / "node_modules"
    store.parent.mkdir(parents=True)
    outside = None
    if kind == "symlink":
        outside = tmp_path / "outside-store"
        outside.mkdir()
        (outside / "keep.txt").write_text("keep")
        store.symlink_to(outside)
    else:
        store.write_text("stale")

    module.ensure_npm(root, shared, app, relink=False)

    assert store.is_dir()
    assert not store.is_symlink()
    assert (store / ".package-lock.json").is_file()
    assert len(parse_fake_npm_log(log)) == 1
    if outside is not None:
        assert (outside / "keep.txt").read_text() == "keep"


def test_remove_path_ignores_missing_path(tmp_path):
    module = load_module()
    missing = tmp_path / "missing"

    module.remove_path(missing)

    assert not missing.exists()


def test_shared_npm_root_falls_back_for_non_npm_store(tmp_path):
    module = load_module()
    store = tmp_path / "plain" / "node_modules"

    assert module.shared_npm_root(store) == store.parent


def test_materialize_bin_covers_regular_external_and_scoped_entries(tmp_path):
    module = load_module()
    store = tmp_path / "shared" / "npm" / "app" / "key" / "node_modules"
    store_bin = store / ".bin"
    store_bin.mkdir(parents=True)
    regular = store_bin / "regular"
    regular.write_text("#!/bin/sh\n")
    outside = tmp_path / "outside" / "cli.js"
    outside.parent.mkdir()
    outside.write_text("outside\n")
    (store_bin / "escaped").symlink_to(outside)
    (store / "@scope" / "pkg").mkdir(parents=True)
    (store / "@scope" / "pkg" / "cli.js").write_text("scoped\n")
    (store_bin / "scoped").symlink_to("../@scope/pkg/cli.js")
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    deps = {"@scope/pkg": tmp_path / "dep"}

    module.materialize_bin(store, tmp, deps)

    dest_bin = tmp / ".bin"
    store_bin_abs = store.resolve() / ".bin"
    assert os.readlink(dest_bin / "regular") == str(store_bin_abs / "regular")
    assert os.readlink(dest_bin / "escaped") == str(store_bin_abs / "escaped")
    assert os.readlink(dest_bin / "scoped") == "../@scope/pkg/cli.js"


def test_link_node_modules_skips_cleanup_when_tmp_vanishes(tmp_path, monkeypatch):
    module = load_module()
    root = tmp_path / "wt"
    app = Path("share")
    (root / app).mkdir(parents=True)
    (root / app / "package.json").write_text("{}")
    store = tmp_path / "store" / "node_modules"
    make_fake_npm_store(store)

    def vanishing_populate(tmp, store_arg, deps):
        tmp.rmdir()
        raise OSError("build failed")

    monkeypatch.setattr(module, "populate_node_modules", vanishing_populate)
    with pytest.raises(OSError, match="build failed"):
        module.link_node_modules(root, app, store, relink=False)

    assert not (root / app / "node_modules").exists()
    assert not list((root / app).glob(".node_modules.*"))


def test_link_node_modules_failure_without_previous_destination(tmp_path, monkeypatch):
    module = load_module()
    root = tmp_path / "wt"
    app = Path("share")
    (root / app).mkdir(parents=True)
    (root / app / "package.json").write_text("{}")
    store = tmp_path / "store" / "node_modules"
    make_fake_npm_store(store)

    def failing_populate(tmp, store_arg, deps):
        raise OSError("build failed")

    monkeypatch.setattr(module, "populate_node_modules", failing_populate)
    with pytest.raises(OSError, match="build failed"):
        module.link_node_modules(root, app, store, relink=False)

    assert not (root / app / "node_modules").exists()
    assert not list((root / app).glob(".node_modules.*"))


def test_referenced_stores_skips_worktree_that_is_not_directory(monkeypatch, tmp_path):
    module = load_module()
    primary = tmp_path / "primary"
    primary.mkdir()
    not_a_dir = tmp_path / "not-a-dir"
    not_a_dir.write_text("file")
    monkeypatch.setattr(module, "linked_worktrees", lambda root: [not_a_dir])

    assert module.referenced_stores(primary, tmp_path / "shared") == (set(), set())


def test_referenced_stores_rejects_non_string_store_marker(git_worktree, tmp_path):
    module = load_module()
    primary, linked = git_worktree
    marker_dir = linked / "app" / "node_modules"
    marker_dir.mkdir()
    (marker_dir / module.LINK_MARKER).write_text(json.dumps({"store": 123}) + "\n")

    with pytest.raises(RuntimeError, match="store must be a string"):
        module.referenced_stores(primary, tmp_path / "shared")


def test_referenced_stores_ignores_marker_store_outside_shared_npm(
    git_worktree, tmp_path
):
    module = load_module()
    primary, linked = git_worktree
    shared = tmp_path / "shared"
    outside_store = tmp_path / "outside" / "node_modules"
    outside_store.mkdir(parents=True)
    outside_marker = linked / "app" / "node_modules"
    outside_marker.mkdir()
    (outside_marker / module.LINK_MARKER).write_text(
        json.dumps({"store": str(outside_store)}) + "\n"
    )
    included_store = shared / "npm" / "app" / "key" / "node_modules"
    included_store.mkdir(parents=True)
    included_marker = linked / "packages" / "pkg" / "node_modules"
    included_marker.mkdir(parents=True)
    (included_marker / module.LINK_MARKER).write_text(
        json.dumps({"store": str(included_store)}) + "\n"
    )

    py_refs, npm_refs = module.referenced_stores(primary, shared)

    assert py_refs == set()
    assert npm_refs == {included_store.resolve()}
    assert outside_store.resolve() not in npm_refs


def test_gc_candidate_skips_candidate_resolving_outside_root(tmp_path):
    module = load_module()
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    candidate_outside = outside / "candidate"
    candidate_outside.mkdir(parents=True)
    (root / "escaped").symlink_to(outside, target_is_directory=True)
    candidate = root / "escaped" / "candidate"

    module._gc_candidate(
        candidate, root, candidate, set(), tmp_path / "locks" / "x.lock"
    )

    assert candidate_outside.is_dir()


def test_gc_candidate_skips_candidate_that_becomes_symlink_under_lock(
    tmp_path, monkeypatch
):
    module = load_module()
    root = tmp_path / "root"
    candidate = root / "candidate"
    candidate.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()

    @contextmanager
    def replacing_lock(path):
        candidate.rmdir()
        candidate.symlink_to(outside, target_is_directory=True)
        yield True

    monkeypatch.setattr(module, "try_locked_lockfile", replacing_lock)

    module._gc_candidate(
        candidate, root, candidate, set(), tmp_path / "locks" / "x.lock"
    )

    assert candidate.is_symlink()
    assert outside.is_dir()


def test_gc_candidate_skips_candidate_referenced_under_lock(tmp_path, monkeypatch):
    module = load_module()
    root = tmp_path / "root"
    candidate = root / "candidate"
    candidate.mkdir(parents=True)
    references = set()

    @contextmanager
    def adding_lock(path):
        references.add(candidate.resolve())
        yield True

    monkeypatch.setattr(module, "try_locked_lockfile", adding_lock)

    module._gc_candidate(
        candidate, root, candidate, references, tmp_path / "locks" / "x.lock"
    )

    assert candidate.is_dir()


def test_gc_shared_handles_missing_py_root(tmp_path):
    module = load_module()
    shared = tmp_path / "shared"
    npm_hash = shared / "npm" / "app" / "key"
    (npm_hash / "node_modules").mkdir(parents=True)

    module.gc_shared(shared, set(), set())

    assert not npm_hash.exists()


def test_gc_shared_handles_missing_npm_root(tmp_path):
    module = load_module()
    shared = tmp_path / "shared"
    py_key = shared / "py" / "key"
    (py_key / "bin").mkdir(parents=True)

    module.gc_shared(shared, set(), set())

    assert not py_key.exists()


def test_main_deduplicates_repeated_app_selection(monkeypatch, git_worktree, tmp_path):
    module = load_module()
    primary, linked = git_worktree
    shared = tmp_path / "shared"
    monkeypatch.setenv("LEAGUESPHERE_SHARED_ENV", str(shared))
    npm_calls = []
    monkeypatch.setattr(
        module,
        "ensure_npm",
        lambda root, shared_arg, app, relink: npm_calls.append(app),
    )

    assert (
        module.main(["--root", str(linked), "--node", "--app", "app", "--app", "app"])
        == 0
    )
    assert npm_calls == [Path("app")]
