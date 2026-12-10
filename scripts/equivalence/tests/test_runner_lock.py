"""The runner must refuse to start a second run against the same stage DB.

Two overlapping runs write Equivalence gamedays into the one shared database
while the other run reads its probes, which surfaces as bogus list/count diffs.
The lock is advisory (flock) so the kernel releases it even when a run is
OOM-killed or the SSH session dies.
"""

from __future__ import annotations

import fcntl
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import runner  # noqa: E402


def test_acquire_lock_takes_a_free_lock(tmp_path):
    lock = tmp_path / "run.lock"
    handle = runner.acquire_lock(str(lock))
    assert handle is not None
    handle.close()


def test_acquire_lock_refuses_when_held(tmp_path):
    lock = tmp_path / "run.lock"
    first = runner.acquire_lock(str(lock))
    try:
        second = runner.acquire_lock(str(lock))
        assert second is None
    finally:
        first.close()


def test_lock_is_released_when_the_holder_dies(tmp_path):
    lock = tmp_path / "run.lock"
    pid = os.fork()
    if pid == 0:  # child: take the lock and die without releasing it
        handle = runner.acquire_lock(str(lock))
        assert handle is not None
        os._exit(0)
    os.waitpid(pid, 0)
    handle = runner.acquire_lock(str(lock))
    assert handle is not None
    handle.close()


def test_lock_file_records_the_holder(tmp_path):
    lock = tmp_path / "run.lock"
    handle = runner.acquire_lock(str(lock))
    try:
        assert str(os.getpid()) in lock.read_text()
    finally:
        handle.close()
