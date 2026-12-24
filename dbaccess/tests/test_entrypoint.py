"""container/entrypoint.sh: migrate then sync the dbaccess table allow-list.

Prod, stage and demo run the entrypoint with RUN_MIGRATIONS=true on every
deploy. Syncing right after migrate prunes dropped tables (such as the old
passcheck_* rows) and adds new roster_* tables without a manual prod command.
"""

import os
import stat
import subprocess
from pathlib import Path

import pytest

ENTRYPOINT = Path(__file__).resolve().parents[2] / "container" / "entrypoint.sh"

FAKE_PYTHON = """#!/bin/bash
echo "$*" >> "$CALLS"
if [ -n "$FAIL_ON" ] && [ "$2" = "$FAIL_ON" ]; then
    exit 1
fi
"""


@pytest.fixture
def entrypoint(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    python = bin_dir / "python"
    python.write_text(FAKE_PYTHON)
    python.chmod(python.stat().st_mode | stat.S_IEXEC)
    calls = tmp_path / "calls.log"
    started = tmp_path / "started"

    def run(run_migrations="true", fail_on=""):
        env = {
            **os.environ,
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "RUN_MIGRATIONS": run_migrations,
            "CALLS": str(calls),
            "FAIL_ON": fail_on,
        }
        result = subprocess.run(
            ["bash", str(ENTRYPOINT), "touch", str(started)],
            env=env,
            capture_output=True,
            text=True,
        )
        lines = calls.read_text().splitlines() if calls.exists() else []
        return result, lines, started.exists()

    return run


def commands(calls):
    return [call.removeprefix("manage.py ").split()[0] for call in calls]


def test_run_migrations_runs_dbaccess_sync_after_migrate(entrypoint):
    result, calls, started = entrypoint(run_migrations="true")

    assert result.returncode == 0
    assert commands(calls) == ["migrate", "dbaccess_sync_tables"]
    assert "--no-input" in calls[0].split()
    assert started


def test_a_failing_migrate_aborts_before_the_sync(entrypoint):
    result, calls, started = entrypoint(run_migrations="true", fail_on="migrate")

    assert result.returncode != 0
    assert commands(calls) == ["migrate"]
    assert not started


def test_a_failing_sync_aborts_startup(entrypoint):
    result, calls, started = entrypoint(
        run_migrations="true",
        fail_on="dbaccess_sync_tables",
    )

    assert result.returncode != 0
    assert commands(calls) == ["migrate", "dbaccess_sync_tables"]
    assert not started


def test_without_run_migrations_neither_command_runs(entrypoint):
    result, calls, started = entrypoint(run_migrations="false")

    assert result.returncode == 0
    assert calls == []
    assert started
