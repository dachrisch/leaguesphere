"""Both equivalence suites must collect together under pytest.

The backend and frontend suites each contain a ``test_runner.py`` and import a
module named ``runner`` from their own directory.  With pytest's default
"prepend" import mode those basenames collided on the rootdir import path, so
``build-test-django`` failed with five collection errors on push:master.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
COLLECT_PATHS = ("scripts/equivalence/tests", "scripts/equivalence/frontend/tests")


def collect_both_suites():
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "-p",
            "no:cacheprovider",
            "-o",
            "addopts=",
            "-o",
            "DJANGO_SETTINGS_MODULE=league_manager.settings.test_sqlite",
            *COLLECT_PATHS,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def test_both_equivalence_suites_collect_without_errors():
    result = collect_both_suites()

    assert result.returncode == 0, result.stdout + result.stderr
    for path in COLLECT_PATHS:
        assert f"{path}/test_runner.py::" in result.stdout


def test_backend_and_frontend_runner_tests_are_distinct_modules():
    import equivalence.frontend.tests.test_runner as frontend_tests
    import equivalence.tests.test_runner as backend_tests

    assert backend_tests.__name__ == "equivalence.tests.test_runner"
    assert frontend_tests.__name__ == "equivalence.frontend.tests.test_runner"
    assert callable(backend_tests.runner.compare_scenario_runs)
