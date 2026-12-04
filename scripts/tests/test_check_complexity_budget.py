"""Tests for scripts/check_complexity_budget.py."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("radon")

SCRIPT = Path(__file__).resolve().parents[1] / "check_complexity_budget.py"
REPO = Path(__file__).resolve().parents[2]


@pytest.fixture()
def gate():
    spec = importlib.util.spec_from_file_location("check_complexity_budget", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Result:
    def __init__(self, stdout="", returncode=0):
        self.stdout = stdout
        self.returncode = returncode


def function(name, score, indent=""):
    """Source of a function whose radon complexity is ``score``."""
    body = "".join(
        f"{indent}    if x == {i}:\n{indent}        x += 1\n" for i in range(score - 1)
    )
    return f"{indent}def {name}(x):\n{body}{indent}    return x\n"


def method(cls, name, score):
    return f"class {cls}:\n" + function(name, score, indent="    ")


def fake_git(module, monkeypatch, tracked, untracked=(), base=None, merge_base=True):
    base = base or {}

    def run(root, *args):
        if args[0] == "merge-base":
            return Result("base-sha\n" if merge_base else "", 0 if merge_base else 1)
        if args[0] == "diff":
            return Result("\n".join(tracked) + "\n")
        if args[0] == "ls-files":
            return Result("\n".join(untracked) + "\n")
        if args[0] == "show":
            path = args[1].split(":", 1)[1]
            if path not in base:
                return Result("", 128)
            return Result(base[path])
        raise AssertionError(args)

    monkeypatch.setattr(module, "git", run)


def write(root, name, source):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")


def test_new_function_at_e_fails(gate, tmp_path, monkeypatch):
    write(tmp_path, "app/service.py", function("big", 31))
    fake_git(gate, monkeypatch, [], ["app/service.py"])
    assert gate.violations(str(tmp_path), "origin/master") == [
        "app/service.py: big reached E (31), was new"
    ]


def test_new_function_at_d_passes(gate, tmp_path, monkeypatch):
    write(tmp_path, "app/service.py", function("ok", 30))
    fake_git(gate, monkeypatch, [], ["app/service.py"])
    assert gate.violations(str(tmp_path), "origin/master") == []


def test_function_climbing_to_e_fails(gate, tmp_path, monkeypatch):
    write(tmp_path, "app/service.py", method("View", "get", 32))
    fake_git(
        gate,
        monkeypatch,
        ["app/service.py"],
        base={"app/service.py": method("View", "get", 30)},
    )
    assert gate.violations(str(tmp_path), "origin/master") == [
        "app/service.py: View.get reached E (32), was D (30)"
    ]


def test_function_already_at_e_unchanged_or_simpler_passes(gate, tmp_path, monkeypatch):
    write(tmp_path, "app/a.py", function("same", 35))
    write(tmp_path, "app/b.py", function("simpler", 40))
    fake_git(
        gate,
        monkeypatch,
        ["app/a.py", "app/b.py"],
        base={"app/a.py": function("same", 35), "app/b.py": function("simpler", 41)},
    )
    assert gate.violations(str(tmp_path), "origin/master") == []


def test_function_already_at_e_getting_worse_fails(gate, tmp_path, monkeypatch):
    write(tmp_path, "app/a.py", function("worse", 36))
    fake_git(gate, monkeypatch, ["app/a.py"], base={"app/a.py": function("worse", 35)})
    assert gate.violations(str(tmp_path), "origin/master") == [
        "app/a.py: worse got more complex at E (35 -> 36)"
    ]


def test_function_moved_verbatim_to_new_module_passes(gate, tmp_path, monkeypatch):
    write(tmp_path, "app/views.py", "")
    write(tmp_path, "app/views_split.py", function("moved", 33))
    fake_git(
        gate,
        monkeypatch,
        ["app/views.py"],
        ["app/views_split.py"],
        base={"app/views.py": function("moved", 33)},
    )
    assert gate.violations(str(tmp_path), "origin/master") == []


def test_ambiguous_move_is_judged_as_new(gate, tmp_path, monkeypatch):
    write(tmp_path, "app/one.py", "")
    write(tmp_path, "app/two.py", "")
    write(tmp_path, "app/new.py", function("dup", 33))
    fake_git(
        gate,
        monkeypatch,
        ["app/one.py", "app/two.py"],
        ["app/new.py"],
        base={"app/one.py": function("dup", 33), "app/two.py": function("dup", 33)},
    )
    assert gate.violations(str(tmp_path), "origin/master") == [
        "app/new.py: dup reached E (33), was new"
    ]


def test_excluded_and_deleted_and_unparsable_files_pass(gate, tmp_path, monkeypatch):
    big = function("big", 40)
    for name in (
        "app/tests/helpers.py",
        "app/migrations/0001_x.py",
        "app/test_x.py",
        "app/tests.py",
        "app/conftest.py",
        "app/readme.md",
    ):
        write(tmp_path, name, big)
    write(tmp_path, "app/broken.py", "def broken(:\n")
    fake_git(
        gate,
        monkeypatch,
        ["app/deleted.py", "app/broken.py"],
        [
            "app/tests/helpers.py",
            "app/migrations/0001_x.py",
            "app/test_x.py",
            "app/tests.py",
            "app/conftest.py",
            "app/readme.md",
        ],
        base={"app/deleted.py": big},
        merge_base=False,
    )
    assert gate.violations(str(tmp_path), "origin/master") == []


def test_class_without_methods_is_not_a_function(gate):
    assert gate.complexities("class Empty:\n    x = 1\n") == {}


def test_main_failure_and_success(gate, tmp_path, monkeypatch, capsys):
    write(tmp_path, "app/service.py", function("big", 31))
    fake_git(gate, monkeypatch, [], ["app/service.py"])
    assert gate.main(["--root", str(tmp_path)]) == 1
    assert "complexity budget: app/service.py" in capsys.readouterr().err

    monkeypatch.undo()
    fake_git(gate, monkeypatch, [], [])
    assert gate.main(["--root", str(tmp_path), "--base", "main"]) == 0
    assert "complexity budget OK" in capsys.readouterr().out


def test_git_runs_without_raising(gate):
    assert gate.git(str(REPO), "--version").returncode == 0


def test_ci_installs_the_pinned_radon():
    pin = re.search(r'"radon==([^"]+)"', (REPO / "pyproject.toml").read_text())
    ci = (REPO / ".circleci" / "continue.yml").read_text(encoding="utf-8")
    assert pin is not None
    assert f"radon=={pin.group(1)}" in ci
