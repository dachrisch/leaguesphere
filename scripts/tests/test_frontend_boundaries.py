"""Tests for scripts/check_frontend_boundaries.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_frontend_boundaries.py"
REPO = Path(__file__).resolve().parents[2]


@pytest.fixture()
def gate():
    spec = importlib.util.spec_from_file_location("check_frontend_boundaries", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_config(root, app, body):
    directory = root / app
    directory.mkdir(parents=True)
    (directory / "eslint.config.mjs").write_text(body, encoding="utf-8")


def test_real_tree_passes(gate):
    assert gate.check(str(REPO)) == []


def test_missing_config_fails(gate, tmp_path):
    problems = gate.check(str(tmp_path))
    assert problems
    assert "missing eslint.config.mjs" in problems[0]


def test_missing_rule_block_fails(gate, tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "APPS", {"share": True})
    write_config(tmp_path, "share", "export default [];\n")
    assert any("no-restricted-imports" in p for p in gate.check(str(tmp_path)))


def test_missing_axios_fails(gate, tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "APPS", {"share": True})
    write_config(
        tmp_path,
        "share",
        "no-restricted-imports __tests__/** testdata/** src/**",
    )
    assert any("axios" in p for p in gate.check(str(tmp_path)))


def test_scorecard_axios_override_passes(gate, tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "APPS", {"scorecard": False})
    write_config(
        tmp_path,
        "scorecard",
        "no-restricted-imports __tests__/** testdata/** src/**",
    )
    assert gate.check(str(tmp_path)) == []


def test_main_reports_failure(gate, capsys, monkeypatch):
    monkeypatch.setattr(gate, "APPS", {"share": True})
    assert gate.main(["--root", "/nonexistent"]) == 1
    assert "frontend boundaries" in capsys.readouterr().err


def test_main_success_real_tree(gate, capsys):
    assert gate.main(["--root", str(REPO)]) == 0
    assert "frontend boundaries OK" in capsys.readouterr().out
