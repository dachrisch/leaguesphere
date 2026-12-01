#!/usr/bin/env python3
"""Presence gate for the Phase 5 ESLint boundary rules.

ESLint enforces the rules; this stdlib check makes a silent removal fail CI.
Every listed app's flat config must contain ``no-restricted-imports`` with the
test/testdata and cross-app patterns, and ``axios`` unless the app has a
documented v1 override.

Usage::

    python3 scripts/check_frontend_boundaries.py [--root .]
"""

from __future__ import annotations

import argparse
import pathlib
import sys

# app directory -> whether the axios restriction is required
APPS = {
    "scorecard": False,  # v1 still imports axios directly until N4
    "scorecard_v2": True,
    "liveticker": True,
    "passcheck": True,
    "gameday_designer": True,
    "journey_dashboard": True,
    "help_chat": False,  # no HTTP client dependency; uses plain fetch
    "share": True,
    "packages/ls-client": True,
}
CONFIG = "eslint.config.mjs"
BASE_TOKENS = ("no-restricted-imports", "__tests__/**", "testdata/**", "src/**")


def check(root):
    root = pathlib.Path(root)
    problems = []
    for app, needs_axios in APPS.items():
        config = root / app / CONFIG
        if not config.is_file():
            problems.append(f"{app}: missing {CONFIG}")
            continue
        text = config.read_text(encoding="utf-8")
        missing = [token for token in BASE_TOKENS if token not in text]
        if needs_axios and "axios" not in text:
            missing.append("axios")
        if missing:
            problems.append(f"{app}: missing {', '.join(missing)}")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    args = parser.parse_args(argv)
    problems = check(args.root)
    if problems:
        for problem in problems:
            print(f"frontend boundaries: {problem}", file=sys.stderr)
        return 1
    print(f"frontend boundaries OK: {len(APPS)} apps")
    return 0


if __name__ == "__main__":
    sys.exit(main())
