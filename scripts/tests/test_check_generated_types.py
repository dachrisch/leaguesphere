"""Tests for scripts/check_generated_types.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_generated_types.py"


@pytest.fixture()
def gate():
    spec = importlib.util.spec_from_file_location("check_generated_types", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_unified_diff_names_both_sides(gate):
    diff = gate.unified_diff("export type A = 1;\n", "export type A = 2;\n")

    assert "generated/api.d.ts (committed)" in diff
    assert "generated/api.d.ts (regenerated)" in diff
    assert "-export type A = 1;" in diff
    assert "+export type A = 2;" in diff


def test_check_passes_when_the_types_match(gate, tmp_path, monkeypatch, capsys):
    generated = tmp_path / "api.ts"
    generated.write_text("export type A = 1;\n", encoding="utf-8")
    monkeypatch.setattr(gate, "GENERATED_PATH", generated)
    monkeypatch.setattr(
        gate,
        "generate_types",
        lambda target: Path(target).write_text(
            "export type A = 1;\n", encoding="utf-8"
        ),
    )

    assert gate.main([]) == 0
    assert "up to date" in capsys.readouterr().out


def test_check_fails_and_prints_the_drift(gate, tmp_path, monkeypatch, capsys):
    generated = tmp_path / "api.ts"
    generated.write_text("export type A = 1;\n", encoding="utf-8")
    monkeypatch.setattr(gate, "GENERATED_PATH", generated)
    monkeypatch.setattr(
        gate,
        "generate_types",
        lambda target: Path(target).write_text(
            "export type A = 2;\n", encoding="utf-8"
        ),
    )

    assert gate.main([]) == 1
    stderr = capsys.readouterr().err
    assert "+export type A = 2;" in stderr
    assert "--update" in stderr


def test_update_writes_the_generated_types(gate, tmp_path, monkeypatch, capsys):
    generated = tmp_path / "nested" / "api.ts"
    monkeypatch.setattr(gate, "GENERATED_PATH", generated)
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    monkeypatch.setattr(
        gate,
        "generate_types",
        lambda target: Path(target).write_text(
            "export type A = 1;\n", encoding="utf-8"
        ),
    )

    assert gate.main(["--update"]) == 0
    assert generated.read_text(encoding="utf-8") == "export type A = 1;\n"
    assert "Wrote" in capsys.readouterr().out


def test_the_generator_is_pinned(gate):
    name, _, version = gate.GENERATOR_PACKAGE.partition("@")

    assert name == "openapi-typescript"
    assert version.count(".") == 2
