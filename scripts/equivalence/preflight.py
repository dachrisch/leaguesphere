#!/usr/bin/env python3
"""Preflight for an agent-stage equivalence run (cheap checks, before 20 minutes).

Every check here caught a wasted run during the W1-W3 waves:

- both sides answer through the proxy (a dead side = TLS flake or a restart);
- ``ref`` and ``cand`` report the SHAs the issue expects (a stale image proves
  nothing);
- both sides serve the **same release** - a different version footer shows up
  as ``line N`` / ``line N+2`` diffs on every HTML probe;
- no other run holds the lock;
- optionally, the candidate's migrations are applied (``--migrate-container``).

Usage::

    python3 scripts/equivalence/preflight.py \\
        --ref http://127.0.0.1:18081 --cand http://127.0.0.1:18082 \\
        --expect-ref-sha 9d9c9ff4c --expect-cand-sha a25dc0882

Exits 0 when every check passes, 1 otherwise (each problem is printed).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import transport  # noqa: E402
import runner  # noqa: E402

VERSION_RE = re.compile(r"releases/tag/(v[0-9][^\"']*)")


def version_from_login_page(html: str) -> str | None:
    """The release shown in the page footer (``vX.Y.Z``), or None."""
    match = VERSION_RE.search(html)
    return match.group(1).lstrip("v") if match else None


def compare_versions(ref: str | None, cand: str | None) -> str | None:
    """A problem line when the two sides serve different releases."""
    if ref is None or cand is None or ref == cand:
        return None
    return (
        f"ref serves v{ref} but cand serves v{cand} - every HTML probe will "
        f"differ in the footer; rebuild one side from the same release"
    )


def compare_sha(label: str, actual: str, expected: str | None) -> str | None:
    if expected is None or actual.startswith(expected):
        return None
    return f"{label} reports {actual[:9]} but {expected[:9]} was expected"


def side_sha(session) -> str:
    response = session.request("/health/version/")
    if response.status != 200:
        raise RuntimeError(f"/health/version/ answered {response.status}")
    return response.json().get("sha", "unknown")


def side_version(session) -> str | None:
    return version_from_login_page(session.request("/login/").body)


def migrations_problem(container: str) -> str | None:
    result = subprocess.run(
        ["docker", "exec", container, "python", "manage.py", "migrate", "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return (
            f"{container} has unapplied migrations (migrate --check rc="
            f"{result.returncode}) - apply them before the run"
        )
    return None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="agent-stage run preflight")
    parser.add_argument("--ref", required=True)
    parser.add_argument("--cand", required=True)
    parser.add_argument("--username", default="", help="basic-auth user for the proxy")
    parser.add_argument("--password", default="")
    parser.add_argument("--expect-ref-sha", default=None)
    parser.add_argument("--expect-cand-sha", default=None)
    parser.add_argument(
        "--migrate-container",
        action="append",
        default=[],
        help="container to run `manage.py migrate --check` in (repeatable)",
    )
    parser.add_argument("--lock-file", default=runner.DEFAULT_LOCK)
    args = parser.parse_args(argv)

    problems = []
    lock = runner.acquire_lock(args.lock_file)
    if lock is None:
        problems.append(
            f"another run holds {args.lock_file} "
            f"(pid, started: {runner.lock_holder(args.lock_file)})"
        )

    shas = {}
    versions = {}
    for label, base in (("ref", args.ref), ("cand", args.cand)):
        session = transport.Session(
            base, username=args.username, password=args.password
        )
        try:
            shas[label] = side_sha(session)
            versions[label] = side_version(session)
        except Exception as error:  # noqa: BLE001 - any failure is a problem line
            problems.append(f"{label} ({base}) is not answering: {error}")

    if "ref" in shas:
        print(f"ref  {args.ref}  sha {shas['ref'][:9]}  release {versions.get('ref')}")
        problem = compare_sha("ref", shas["ref"], args.expect_ref_sha)
        if problem:
            problems.append(problem)
    if "cand" in shas:
        print(
            f"cand {args.cand} sha {shas['cand'][:9]}  release {versions.get('cand')}"
        )
        problem = compare_sha("cand", shas["cand"], args.expect_cand_sha)
        if problem:
            problems.append(problem)

    if "ref" in versions and "cand" in versions:
        problem = compare_versions(versions["ref"], versions["cand"])
        if problem:
            problems.append(problem)

    for container in args.migrate_container:
        problem = migrations_problem(container)
        if problem:
            problems.append(problem)

    if lock is not None:
        lock.close()

    if problems:
        print("\nPREFLIGHT FAILED:")
        for line in problems:
            print(f"  - {line}")
        return 1
    print("\nPREFLIGHT OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
