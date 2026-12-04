"""Tests for scripts/check_generated_vocabulary.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_generated_vocabulary.py"


@pytest.fixture()
def gate():
    spec = importlib.util.spec_from_file_location("check_generated_vocabulary", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_unified_diff_names_both_sides(gate):
    diff = gate.unified_diff("wire: 'A',\n", "wire: 'B',\n")

    assert "vocabulary.ts (committed)" in diff
    assert "vocabulary.ts (regenerated)" in diff
    assert "-wire: 'A'," in diff
    assert "+wire: 'B'," in diff


def test_check_passes_when_the_module_matches(gate, tmp_path, monkeypatch, capsys):
    generated = tmp_path / "vocabulary.ts"
    generated.write_text("export const EVENTS = {};\n", encoding="utf-8")
    monkeypatch.setattr(gate, "GENERATED_PATH", generated)
    monkeypatch.setattr(
        gate,
        "generate_vocabulary",
        lambda target: Path(target).write_text(
            "export const EVENTS = {};\n", encoding="utf-8"
        ),
    )

    assert gate.main([]) == 0
    assert "up to date" in capsys.readouterr().out


def test_check_fails_and_prints_the_drift(gate, tmp_path, monkeypatch, capsys):
    generated = tmp_path / "vocabulary.ts"
    generated.write_text("wire: 'A',\n", encoding="utf-8")
    monkeypatch.setattr(gate, "GENERATED_PATH", generated)
    monkeypatch.setattr(
        gate,
        "generate_vocabulary",
        lambda target: Path(target).write_text("wire: 'B',\n", encoding="utf-8"),
    )

    assert gate.main([]) == 1
    stderr = capsys.readouterr().err
    assert "+wire: 'B'," in stderr
    assert "--update" in stderr


def test_update_writes_the_generated_module(gate, tmp_path, monkeypatch, capsys):
    generated = tmp_path / "nested" / "vocabulary.ts"
    monkeypatch.setattr(gate, "GENERATED_PATH", generated)
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    monkeypatch.setattr(
        gate,
        "generate_vocabulary",
        lambda target: Path(target).write_text(
            "export const EVENTS = {};\n", encoding="utf-8"
        ),
    )

    assert gate.main(["--update"]) == 0
    assert generated.read_text(encoding="utf-8") == "export const EVENTS = {};\n"
    assert "Wrote" in capsys.readouterr().out
