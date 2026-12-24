"""Unit tests for scripts/worktree_env.py (stdlib-only, no DB needed)."""

from __future__ import annotations

import importlib.util
import json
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
