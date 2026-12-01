"""Tests for scripts/check_adr_index.py (stdlib fixture-based)."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_adr_index.py"
REPO = Path(__file__).resolve().parents[2]


@pytest.fixture()
def gate():
    spec = importlib.util.spec_from_file_location("check_adr_index", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_tree(tmp_path, files, index):
    adr = tmp_path / "docs/topics/architecture/adr"
    adr.mkdir(parents=True)
    for name, body in files.items():
        (adr / name).write_text(body, encoding="utf-8")
    (adr / "README.md").write_text(index, encoding="utf-8")
    return tmp_path


def test_valid_tree_passes(gate, tmp_path):
    root = make_tree(
        tmp_path,
        {"0001-a.md": "# A\n\n## Status\n\n**Accepted** (now).\n"},
        "# Index\n\n- [0001](0001-a.md)\n",
    )
    assert gate.check(str(root)) == []


def test_missing_status_fails(gate, tmp_path):
    root = make_tree(
        tmp_path, {"0001-a.md": "# A\n"}, "# Index\n\n- [0001](0001-a.md)\n"
    )
    assert any("Status" in p for p in gate.check(str(root)))


def test_invalid_status_fails(gate, tmp_path):
    root = make_tree(
        tmp_path,
        {"0001-a.md": "# A\n\n## Status\n\n**Completed**.\n"},
        "# Index\n\n- [0001](0001-a.md)\n",
    )
    assert any("invalid Status" in p for p in gate.check(str(root)))


def test_unlinked_adr_fails(gate, tmp_path):
    root = make_tree(
        tmp_path,
        {"0001-a.md": "# A\n\n## Status\n\n**Accepted**.\n"},
        "# Index\n",
    )
    assert any("not linked" in p for p in gate.check(str(root)))


def test_broken_index_link_fails(gate, tmp_path):
    root = make_tree(
        tmp_path,
        {"0001-a.md": "# A\n\n## Status\n\n**Accepted**.\n"},
        "# Index\n\n- [missing](0002-missing.md)\n- [0001](0001-a.md)\n",
    )
    assert any("broken link" in p for p in gate.check(str(root)))


def test_number_gaps_allowed(gate, tmp_path):
    root = make_tree(
        tmp_path,
        {
            "0001-a.md": "# A\n\n## Status\n\n**Accepted**.\n",
            "0024-b.md": "# B\n\n## Status\n\n**Proposed**.\n",
        },
        "# Index\n\n- [0001](0001-a.md)\n- [0024](0024-b.md)\n",
    )
    assert gate.check(str(root)) == []


def test_missing_directory_fails(gate, tmp_path):
    assert gate.check(str(tmp_path))[0].startswith("missing ADR directory")


def test_real_tree_passes(gate):
    assert gate.check(str(REPO)) == []


def test_module_entrypoint_real_tree():
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(REPO)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "ADR index OK" in result.stdout


def test_missing_index_fails(gate, tmp_path):
    (tmp_path / "docs/topics/architecture/adr").mkdir(parents=True)
    assert gate.check(str(tmp_path))[0].startswith("missing ADR index")


def test_main_reports_failure(gate, tmp_path, capsys):
    (tmp_path / "docs/topics/architecture/adr").mkdir(parents=True)
    assert gate.main(["--root", str(tmp_path)]) == 1
    assert "ADR index" in capsys.readouterr().err


def test_main_success(gate, tmp_path, capsys):
    root = make_tree(
        tmp_path,
        {"0001-a.md": "# A\n\n## Status\n\n**Accepted**.\n"},
        "# Index\n\n- [0001](0001-a.md)\n",
    )
    assert gate.main(["--root", str(root)]) == 0
    assert "ADR index OK" in capsys.readouterr().out
