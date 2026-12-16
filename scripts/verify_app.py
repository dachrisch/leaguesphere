#!/usr/bin/env python3
"""One-command local verification for a frontend app (Phase 5, #2541).

Runs, from the app directory: ``test:coverage``, ``eslint``, ``typecheck`` and
``build`` when present, then the Phase 4 diff-scoped frontend branch gate.
``ls-client`` runs its own scripts and relies on its 100 % thresholds.

Usage::

    python3 scripts/verify_app.py --app <name> [--base origin/master] [--root .]
"""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys

# name -> (directory, shard, package_only)
APPS = {
    "scorecard": ("scorecard", "scorecard", False),
    "scorecard-v2": ("scorecard_v2", "scorecard-v2", False),
    "liveticker": ("liveticker", "liveticker", False),
    "passcheck": ("passcheck", "passcheck", False),
    "gameday-designer": ("gameday_designer", "gameday-designer", False),
    "journey-dashboard": ("journey_dashboard", "journey-dashboard", False),
    "help-chat": ("help_chat", "help-chat", False),
    "share": ("share", "share", False),
    "ls-client": ("packages/ls-client", "", True),
}
COVERAGE_JSON = "coverage/coverage-final.json"


class VerifyError(RuntimeError):
    pass


def scripts_of(app_dir):
    package = app_dir / "package.json"
    if not package.is_file():
        raise VerifyError(f"missing package.json in {app_dir}")
    return json.loads(package.read_text(encoding="utf-8")).get("scripts", {})


def run(command, cwd):
    print("+", " ".join(command), flush=True)
    result = subprocess.run(command, cwd=cwd, check=False)
    if result.returncode != 0:
        raise VerifyError(
            f"step failed with exit {result.returncode}: {' '.join(command)}"
        )


def verify(app, base, root):
    if app not in APPS:
        raise VerifyError(
            f"unknown app {app!r}; choose one of {', '.join(sorted(APPS))}"
        )
    directory, shard, package_only = APPS[app]
    root = pathlib.Path(root)
    app_dir = root / directory
    scripts = scripts_of(app_dir)

    coverage = app_dir / COVERAGE_JSON
    coverage.unlink(missing_ok=True)
    run(["npm", "run", "test:coverage"], app_dir)
    if not coverage.is_file():
        raise VerifyError(f"test:coverage did not emit {directory}/{COVERAGE_JSON}")
    run(["npm", "run", "eslint"], app_dir)

    for optional in ("typecheck", "build"):
        if optional in scripts:
            run(["npm", "run", optional], app_dir)
        else:
            print(f"- {optional} absent", flush=True)

    if package_only:
        print(f"verify OK: {app} (package thresholds)", flush=True)
        return
    run(
        [
            sys.executable,
            "scripts/check_frontend_branch_coverage.py",
            "--coverage",
            f"{directory}/{COVERAGE_JSON}",
            "--base",
            base,
            "--shard",
            shard,
        ],
        root,
    )
    print(f"verify OK: {app}", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", required=True, choices=sorted(APPS))
    parser.add_argument("--base", default="origin/master")
    parser.add_argument(
        "--root", default=str(pathlib.Path(__file__).resolve().parents[1])
    )
    args = parser.parse_args(argv)
    try:
        verify(args.app, args.base, args.root)
    except VerifyError as error:
        print(f"verify FAILED: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
