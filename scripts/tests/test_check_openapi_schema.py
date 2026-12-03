"""Tests for scripts/check_openapi_schema.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_openapi_schema.py"


@pytest.fixture()
def gate():
    spec = importlib.util.spec_from_file_location("check_openapi_schema", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_unified_diff_names_both_sides(gate):
    diff = gate.unified_diff("a: 1\n", "a: 2\n")
    assert "schema/openapi.yaml (committed)" in diff
    assert "schema/openapi.yaml (regenerated)" in diff
    assert "-a: 1" in diff
    assert "+a: 2" in diff


def test_check_passes_when_the_document_matches(gate, tmp_path, monkeypatch, capsys):
    schema = tmp_path / "openapi.yaml"
    schema.write_text("openapi: 3.0.3\n", encoding="utf-8")
    monkeypatch.setattr(gate, "SCHEMA_PATH", schema)
    monkeypatch.setattr(
        gate,
        "generate_schema",
        lambda target: Path(target).write_text("openapi: 3.0.3\n", encoding="utf-8"),
    )

    assert gate.main([]) == 0
    assert "up to date" in capsys.readouterr().out


def test_check_fails_and_prints_the_drift(gate, tmp_path, monkeypatch, capsys):
    schema = tmp_path / "openapi.yaml"
    schema.write_text("openapi: 3.0.3\n", encoding="utf-8")
    monkeypatch.setattr(gate, "SCHEMA_PATH", schema)
    monkeypatch.setattr(
        gate,
        "generate_schema",
        lambda target: Path(target).write_text(
            "openapi: 3.0.3\ninfo:\n  title: changed\n", encoding="utf-8"
        ),
    )

    assert gate.main([]) == 1
    stderr = capsys.readouterr().err
    assert "+  title: changed" in stderr
    assert "--update" in stderr


def test_update_writes_the_generated_document(gate, tmp_path, monkeypatch, capsys):
    schema = tmp_path / "nested" / "openapi.yaml"
    monkeypatch.setattr(gate, "SCHEMA_PATH", schema)
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    monkeypatch.setattr(
        gate,
        "generate_schema",
        lambda target: Path(target).write_text("openapi: 3.0.3\n", encoding="utf-8"),
    )

    assert gate.main(["--update"]) == 0
    assert schema.read_text(encoding="utf-8") == "openapi: 3.0.3\n"
    assert "Wrote" in capsys.readouterr().out
