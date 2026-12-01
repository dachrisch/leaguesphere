#!/usr/bin/env python3
"""Stop new god modules: a minimal changed-file size budget (Phase 5, #2541).

Rules:

* a newly created source file must not exceed 900 lines;
* a changed file must not newly cross 900 lines;
* files already above 900 are grandfathered (N4 splits them).

Migrations, tests, ``__tests__``, ``*.legacy.*``, ``*.d.ts`` and build configs
are excluded. Stdlib only.

Usage::

    python3 scripts/check_source_size_budget.py --base origin/master [--root .]
"""

from __future__ import annotations

import argparse
import pathlib
import subprocess
import sys

LIMIT = 900
SOURCE_SUFFIXES = {".py", ".ts", ".tsx", ".js", ".jsx"}
BUILD_CONFIG_NAMES = {
    "vite.config",
    "vitest.config",
    "eslint.config",
    "tsconfig",
    "postcss.config",
    "tailwind.config",
}
EXCLUDED_PARTS = {"tests", "__tests__", "migrations", "node_modules"}


def git(root, *args):
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=False
    )


def is_source(path):
    p = pathlib.PurePosixPath(path)
    if p.suffix not in SOURCE_SUFFIXES:
        return False
    if EXCLUDED_PARTS.intersection(p.parts):
        return False
    if p.name.endswith(".d.ts") or ".legacy." in p.name:
        return False
    if p.stem in BUILD_CONFIG_NAMES or p.name in {
        "package.json",
        "package-lock.json",
    }:
        return False
    return not p.name.startswith("test_") and p.name != "conftest.py"


def resolve_base(root, base):
    result = git(root, "merge-base", base, "HEAD")
    if result.returncode == 0 and result.stdout.strip():
        return result.stdout.strip()
    return base


def line_count(root, revision, path):
    if revision is None:
        target = pathlib.Path(root) / path
        if not target.is_file():
            return None
        return len(target.read_text(encoding="utf-8", errors="replace").splitlines())
    result = git(root, "show", f"{revision}:{path}")
    if result.returncode != 0:
        return None
    return len(result.stdout.splitlines())


def changed_files(root, base):
    tracked = git(root, "diff", "--name-only", base).stdout.splitlines()
    untracked = git(
        root, "ls-files", "--others", "--exclude-standard"
    ).stdout.splitlines()
    return sorted(set(tracked) | set(untracked))


def violations(root, base):
    merge_base = resolve_base(root, base)
    problems = []
    for path in changed_files(root, merge_base):
        if not is_source(path):
            continue
        head = line_count(root, None, path)
        before = line_count(root, merge_base, path)
        if head is None:
            continue
        if before is None and head > LIMIT:
            problems.append(f"{path}: new file is {head} lines (> {LIMIT})")
        elif before is not None and before <= LIMIT < head:
            problems.append(f"{path}: crossed {LIMIT} lines ({before} -> {head})")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="origin/master")
    parser.add_argument("--root", default=".")
    args = parser.parse_args(argv)
    problems = violations(args.root, args.base)
    if problems:
        for problem in problems:
            print(f"size budget: {problem}", file=sys.stderr)
        return 1
    print(f"size budget OK: no new or newly-crossed file over {LIMIT} lines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
