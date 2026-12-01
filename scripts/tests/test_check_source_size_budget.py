"""Tests for scripts/check_source_size_budget.py."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_source_size_budget.py"


@pytest.fixture()
def gate():
    spec = importlib.util.spec_from_file_location("check_source_size_budget", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Result:
    def __init__(self, stdout="", returncode=0):
        self.stdout = stdout
        self.returncode = returncode


def fake_git_factory(
    module, monkeypatch, tracked, untracked, base_lines=None, merge_base=True
):
    def fake_git(root, *args):
        if args[0] == "merge-base":
            return Result("base-sha\n" if merge_base else "", 0 if merge_base else 1)
        if args[0] == "diff":
            return Result("\n".join(tracked) + ("\n" if tracked else ""))
        if args[0] == "ls-files":
            return Result("\n".join(untracked) + ("\n" if untracked else ""))
        if args[0] == "show":
            path = args[1].split(":", 1)[1]
            if base_lines is None or path not in base_lines:
                return Result("", 1)
            return Result("x\n" * base_lines[path])
        raise AssertionError(args)

    monkeypatch.setattr(module, "git", fake_git)


def make_file(root, name, lines):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x\n" * lines, encoding="utf-8")


def test_new_file_over_limit_fails(gate, tmp_path, monkeypatch):
    make_file(tmp_path, "app/new.py", 901)
    fake_git_factory(gate, monkeypatch, [], ["app/new.py"])
    assert gate.violations(str(tmp_path), "origin/master")


def test_new_file_at_limit_passes(gate, tmp_path, monkeypatch):
    make_file(tmp_path, "app/new.py", 900)
    fake_git_factory(gate, monkeypatch, [], ["app/new.py"])
    assert gate.violations(str(tmp_path), "origin/master") == []


def test_changed_file_crossing_limit_fails(gate, tmp_path, monkeypatch):
    make_file(tmp_path, "app/old.py", 901)
    fake_git_factory(gate, monkeypatch, ["app/old.py"], [], {"app/old.py": 899})
    assert gate.violations(str(tmp_path), "origin/master")


def test_grandfathered_file_edited_passes(gate, tmp_path, monkeypatch):
    make_file(tmp_path, "app/huge.py", 1000)
    fake_git_factory(gate, monkeypatch, ["app/huge.py"], [], {"app/huge.py": 950})
    assert gate.violations(str(tmp_path), "origin/master") == []


def test_excluded_paths_ignored(gate, tmp_path, monkeypatch):
    for name in (
        "app/tests/test_x.py",
        "app/__tests__/x.ts",
        "app/migrations/0001.py",
        "app/x.legacy.ts",
        "app/types.d.ts",
        "app/vite.config.ts",
        "app/test_thing.py",
        "app/conftest.py",
        "app/readme.md",
    ):
        make_file(tmp_path, name, 1000)
    fake_git_factory(
        gate,
        monkeypatch,
        [],
        [
            "app/tests/test_x.py",
            "app/__tests__/x.ts",
            "app/migrations/0001.py",
            "app/x.legacy.ts",
            "app/types.d.ts",
            "app/vite.config.ts",
            "app/test_thing.py",
            "app/conftest.py",
            "app/readme.md",
        ],
    )
    assert gate.violations(str(tmp_path), "origin/master") == []


def test_merge_base_fallback_uses_literal_base(gate, tmp_path, monkeypatch):
    make_file(tmp_path, "app/new.py", 901)
    fake_git_factory(gate, monkeypatch, [], ["app/new.py"], merge_base=False)
    assert gate.violations(str(tmp_path), "origin/master")


def test_show_failure_treats_as_new(gate, tmp_path, monkeypatch):
    make_file(tmp_path, "app/old.py", 901)
    fake_git_factory(gate, monkeypatch, ["app/old.py"], [], base_lines=None)
    assert gate.violations(str(tmp_path), "origin/master")


def test_missing_head_file_skipped(gate, tmp_path, monkeypatch):
    fake_git_factory(gate, monkeypatch, ["app/deleted.py"], [], {})
    assert gate.violations(str(tmp_path), "origin/master") == []


def test_main_failure_and_success(gate, tmp_path, monkeypatch, capsys):
    make_file(tmp_path, "app/new.py", 901)
    fake_git_factory(gate, monkeypatch, [], ["app/new.py"])
    assert gate.main(["--root", str(tmp_path)]) == 1
    assert "size budget" in capsys.readouterr().err

    monkeypatch.undo()
    fake_git_factory(gate, monkeypatch, [], [])
    assert gate.main(["--root", str(tmp_path), "--base", "main"]) == 0
    assert "size budget OK" in capsys.readouterr().out
