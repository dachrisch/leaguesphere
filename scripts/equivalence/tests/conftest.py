"""Keep the equivalence tests off the machine-wide run lock.

``runner`` refuses to start while another run holds ``/tmp/ls-equivalence.lock``,
and CI runs this suite in parallel (pytest-xdist). Several tests call
``runner.main`` and would otherwise contend for that one file, failing with the
runner's exit code 2 ("another run holds the lock") depending on scheduling.
Each test gets its own lock file instead; ``test_runner_lock`` exercises the
lock itself with explicit paths.
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import runner  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_run_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "DEFAULT_LOCK", str(tmp_path / "run.lock"))
