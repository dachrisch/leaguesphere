"""Tests for scripts/check_gha_workflow_inventory.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_gha_workflow_inventory.py"
REPO = Path(__file__).resolve().parents[2]


@pytest.fixture()
def gate():
    spec = importlib.util.spec_from_file_location(
        "check_gha_workflow_inventory", SCRIPT
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_workflows(root, files):
    directory = root / ".github/workflows"
    directory.mkdir(parents=True, exist_ok=True)
    for name, body in files.items():
        (directory / name).write_text(body, encoding="utf-8")


def minimal_keep(gate):
    return {name: "on: push\n" for name in gate.KEEP}


def test_real_tree_passes(gate):
    assert gate.check(str(REPO)) == []


def test_dead_workflow_present_fails(gate, tmp_path):
    files = minimal_keep(gate)
    files["ci.yaml"] = "on: workflow_dispatch\n"
    make_workflows(tmp_path, files)
    assert any("still present" in p for p in gate.check(str(tmp_path)))


def test_kept_workflow_missing_fails(gate, tmp_path):
    files = minimal_keep(gate)
    del files["dco.yaml"]
    make_workflows(tmp_path, files)
    assert any(
        "dco.yaml: kept workflow is missing" in p for p in gate.check(str(tmp_path))
    )


def test_kept_workflow_without_trigger_fails(gate, tmp_path):
    files = minimal_keep(gate)
    files["dco.yaml"] = "name: dco\n"
    make_workflows(tmp_path, files)
    assert any("no trigger" in p for p in gate.check(str(tmp_path)))


def test_dangling_uses_fails(gate, tmp_path):
    files = minimal_keep(gate)
    files["dco.yaml"] = (
        "on: push\njobs:\n  x:\n    uses: ./.github/workflows/missing.yaml\n"
    )
    make_workflows(tmp_path, files)
    assert any("uses missing workflow" in p for p in gate.check(str(tmp_path)))


def test_resolved_uses_passes(gate, tmp_path):
    files = minimal_keep(gate)
    files["dco.yaml"] = (
        "on: push\njobs:\n  x:\n    uses: ./.github/workflows/deploy.yaml\n"
    )
    make_workflows(tmp_path, files)
    assert gate.check(str(tmp_path)) == []


def test_missing_directory_fails(gate, tmp_path):
    assert gate.check(str(tmp_path)) == ["missing .github/workflows"]


def test_main_failure_and_success(gate, tmp_path, capsys):
    files = minimal_keep(gate)
    del files["reuse.yaml"]
    make_workflows(tmp_path, files)
    assert gate.main(["--root", str(tmp_path)]) == 1
    assert "GHA inventory" in capsys.readouterr().err

    files = minimal_keep(gate)
    make_workflows(tmp_path, files)
    assert gate.main(["--root", str(tmp_path)]) == 0
    assert "GHA inventory OK" in capsys.readouterr().out
