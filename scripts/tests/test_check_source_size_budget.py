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


def ratchet_git(module, monkeypatch, files, changed=(), base=None, base_list=None):
    """Fake git for the ratchet.

    ``files`` are tracked, ``changed`` is the diff, ``base`` maps a path to its
    base line count and ``base_list`` is the base allowlist text (None: absent).
    """

    def fake_git(root, *args):
        if args[0] == "merge-base":
            return Result("base-sha\n")
        if args == ("ls-files",):
            return Result("\n".join(files) + "\n")
        if args[0] == "ls-files":
            return Result("")
        if args[0] == "diff":
            return Result("\n".join(changed) + "\n")
        if args[0] == "show":
            path = args[1].split(":", 1)[1]
            if path == module.ALLOWLIST:
                if base_list is None:
                    return Result("", 128)
                return Result(base_list)
            if base is None or path not in base:
                return Result("", 128)
            return Result("x\n" * base[path])
        raise AssertionError(args)

    monkeypatch.setattr(module, "git", fake_git)


def write_allowlist(gate, root, *paths):
    target = root / gate.ALLOWLIST
    target.parent.mkdir(parents=True, exist_ok=True)
    body = "# header\n\n" + "".join(f"{path}\n" for path in paths)
    target.write_text(body, encoding="utf-8")


def test_ratchet_unlisted_oversized_file_fails(gate, tmp_path, monkeypatch):
    make_file(tmp_path, "app/big.py", 901)
    make_file(tmp_path, "app/small.py", 10)
    ratchet_git(gate, monkeypatch, ["app/big.py", "app/small.py", "app/tests/t.py"])
    assert gate.ratchet_violations(str(tmp_path), "origin/master") == [
        f"app/big.py: 901 lines (> 900), not in {gate.ALLOWLIST}",
    ]


def test_ratchet_listed_file_unchanged_passes(gate, tmp_path, monkeypatch):
    make_file(tmp_path, "app/big.py", 950)
    write_allowlist(gate, tmp_path, "app/big.py")
    ratchet_git(
        gate,
        monkeypatch,
        ["app/big.py"],
        changed=["app/big.py", "app/gone.py"],
        base={"app/big.py": 950},
        base_list="app/big.py\n",
    )
    assert gate.ratchet_violations(str(tmp_path), "origin/master") == []


def test_ratchet_listed_file_shrinking_passes(gate, tmp_path, monkeypatch):
    make_file(tmp_path, "app/big.py", 940)
    write_allowlist(gate, tmp_path, "app/big.py")
    ratchet_git(
        gate,
        monkeypatch,
        ["app/big.py"],
        changed=["app/big.py"],
        base={"app/big.py": 950},
        base_list="app/big.py\n",
    )
    assert gate.ratchet_violations(str(tmp_path), "origin/master") == []


def test_ratchet_listed_file_growing_fails(gate, tmp_path, monkeypatch):
    make_file(tmp_path, "app/big.py", 951)
    write_allowlist(gate, tmp_path, "app/big.py")
    ratchet_git(
        gate,
        monkeypatch,
        ["app/big.py"],
        changed=["app/big.py"],
        base={"app/big.py": 950},
        base_list="app/big.py\n",
    )
    assert gate.ratchet_violations(str(tmp_path), "origin/master") == [
        "app/big.py: grew above 900 lines (950 -> 951)"
    ]


def test_ratchet_bootstrap_without_base_passes(gate, tmp_path, monkeypatch):
    # no base allowlist and the file is new: only the list itself counts
    make_file(tmp_path, "app/big.py", 951)
    write_allowlist(gate, tmp_path, "app/big.py")
    ratchet_git(gate, monkeypatch, ["app/big.py"], changed=["app/big.py"])
    assert gate.ratchet_violations(str(tmp_path), "origin/master") == []


def test_ratchet_stale_entries_fail(gate, tmp_path, monkeypatch):
    make_file(tmp_path, "app/shrunk.py", 900)
    write_allowlist(gate, tmp_path, "app/shrunk.py", "app/deleted.py")
    ratchet_git(
        gate,
        monkeypatch,
        ["app/shrunk.py"],
        base_list="app/shrunk.py\napp/deleted.py\n",
    )
    assert gate.ratchet_violations(str(tmp_path), "origin/master") == [
        f"app/shrunk.py: now 900 lines (<= 900); delete it from {gate.ALLOWLIST}",
        f"app/deleted.py: listed in {gate.ALLOWLIST} but gone; delete it",
    ]


def test_ratchet_added_entry_fails(gate, tmp_path, monkeypatch):
    make_file(tmp_path, "app/big.py", 950)
    make_file(tmp_path, "app/other.py", 950)
    write_allowlist(gate, tmp_path, "app/big.py", "app/other.py")
    ratchet_git(
        gate,
        monkeypatch,
        ["app/big.py", "app/other.py"],
        base_list="app/big.py\n",
    )
    assert gate.ratchet_violations(str(tmp_path), "origin/master") == [
        f"app/other.py: added to {gate.ALLOWLIST}; it may only shrink"
    ]


def test_generate_writes_sorted_oversized_files(gate, tmp_path, monkeypatch, capsys):
    make_file(tmp_path, "b/big.ts", 1000)
    make_file(tmp_path, "a/big.py", 901)
    make_file(tmp_path, "a/small.py", 5)
    (tmp_path / "scripts").mkdir()
    ratchet_git(gate, monkeypatch, ["b/big.ts", "a/big.py", "a/small.py"])
    assert gate.main(["--root", str(tmp_path), "--generate"]) == 0
    text = (tmp_path / gate.ALLOWLIST).read_text(encoding="utf-8")
    assert text.startswith(gate.HEADER)
    assert gate.read_allowlist(text) == ["a/big.py", "b/big.ts"]
    assert "wrote 2 entries" in capsys.readouterr().out


def test_main_reports_ratchet_failure(gate, tmp_path, monkeypatch, capsys):
    make_file(tmp_path, "app/big.py", 950)
    ratchet_git(gate, monkeypatch, ["app/big.py"], base={"app/big.py": 950})
    assert gate.main(["--root", str(tmp_path)]) == 1
    assert f"not in {gate.ALLOWLIST}" in capsys.readouterr().err
