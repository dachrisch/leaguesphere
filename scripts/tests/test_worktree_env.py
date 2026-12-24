"""Unit tests for scripts/worktree_env.py (stdlib-only, no DB needed)."""

from __future__ import annotations

import fcntl
import importlib.util
import json
import os
import subprocess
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
