"""Run the node tests of scripts/check_props_budget.mjs from pytest.

The checker is JavaScript (it needs the TypeScript compiler API), so its unit
tests live in ``check_props_budget.test.mjs`` and run under ``node --test``.
CI runs them in the designer JS job; this wrapper runs them wherever pytest
runs and node is installed, and skips otherwise.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "check_props_budget.mjs"
NODE_TESTS = REPO / "scripts" / "tests" / "check_props_budget.test.mjs"
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed here")


def has_typescript(app):
    return (REPO / app / "node_modules" / "typescript" / "package.json").is_file()


def test_node_unit_tests_pass():
    result = subprocess.run(
        [NODE, "--test", str(NODE_TESTS)],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("app", ["gameday_designer", "scorecard_v2"])
def test_allowlist_is_current_for_the_real_tree(app):
    if not has_typescript(app):
        pytest.skip(f"run npm ci in {app} to check the real tree")
    result = subprocess.run(
        [NODE, str(SCRIPT), "--app", app, "--base", "HEAD", "--root", str(REPO)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert f"props budget OK ({app})" in result.stdout


def test_missing_app_argument_exits_2():
    result = subprocess.run(
        [NODE, str(SCRIPT)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 2
    assert "--app <directory> is required" in result.stderr
