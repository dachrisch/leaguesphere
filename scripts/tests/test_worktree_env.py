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
