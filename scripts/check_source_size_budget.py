#!/usr/bin/env python3
"""Stop new god modules: a source-file size budget with a ratchet.

Phase 5 (#2541) added the changed-file rules; N4 gate G (#2729) adds the
ratchet:

* a newly created source file must not exceed 900 lines;
* a changed file must not newly cross 900 lines;
* every source file above 900 lines must be listed in the allowlist
  ``scripts/source_size_allowlist.txt``, and a listed file may not grow;
* the allowlist may only shrink: a listed file that is now at or below 900
  lines (or gone) fails until its entry is deleted, and an entry that the
  base revision's allowlist does not hold fails too.

Migrations, tests, ``__tests__``, ``*.legacy.*``, ``*.d.ts`` and build configs
are excluded. Stdlib only.

Usage::

    python3 scripts/check_source_size_budget.py --base origin/master [--root .]

Regenerate the allowlist from the current tree (to bootstrap it or to drop
entries; the base comparison rejects any entry added later)::

    python3 scripts/check_source_size_budget.py --generate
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
ALLOWLIST = "scripts/source_size_allowlist.txt"
HEADER = """\
# Source size budget allowlist (N4 gate G, dachrisch/leaguesphere#2729).
#
# One repo-relative path per line: the source files above 900 lines when the
# ratchet started. A listed file may not grow; an unlisted file may not cross
# 900 lines.
#
# The list may only shrink. A listed file that is at or below 900 lines, or
# gone, fails the check until its entry is deleted, and an entry the base
# revision does not list fails too.
#
# Regenerate (bootstrap, or to drop entries):
#   python3 scripts/check_source_size_budget.py --generate
"""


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


def untracked_files(root):
    return git(root, "ls-files", "--others", "--exclude-standard").stdout.splitlines()


def changed_files(root, base):
    tracked = git(root, "diff", "--name-only", base).stdout.splitlines()
    return sorted(set(tracked) | set(untracked_files(root)))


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


def read_allowlist(text):
    entries = []
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            entries.append(line)
    return entries


def head_allowlist(root):
    target = pathlib.Path(root) / ALLOWLIST
    if not target.is_file():
        return []
    return read_allowlist(target.read_text(encoding="utf-8"))


def base_allowlist(root, revision):
    """The base revision's allowlist, or None before the ratchet existed."""
    result = git(root, "show", f"{revision}:{ALLOWLIST}")
    if result.returncode != 0:
        return None
    return read_allowlist(result.stdout)


def oversized_files(root):
    tracked = git(root, "ls-files").stdout.splitlines()
    sizes = {}
    for path in sorted(set(tracked) | set(untracked_files(root))):
        if not is_source(path):
            continue
        count = line_count(root, None, path)
        if count is not None and count > LIMIT:
            sizes[path] = count
    return sizes


def ratchet_violations(root, base):
    merge_base = resolve_base(root, base)
    listed = head_allowlist(root)
    oversized = oversized_files(root)
    problems = []
    for path, count in oversized.items():
        if path not in listed:
            problems.append(f"{path}: {count} lines (> {LIMIT}), not in {ALLOWLIST}")
    for path in listed:
        count = line_count(root, None, path)
        if count is None:
            problems.append(f"{path}: listed in {ALLOWLIST} but gone; delete it")
        elif count <= LIMIT:
            problems.append(
                f"{path}: now {count} lines (<= {LIMIT}); delete it from {ALLOWLIST}"
            )
    previous = base_allowlist(root, merge_base)
    if previous is not None:
        for path in listed:
            if path not in previous:
                problems.append(f"{path}: added to {ALLOWLIST}; it may only shrink")
    for path in changed_files(root, merge_base):
        if path not in oversized:
            continue
        before = line_count(root, merge_base, path)
        if before is not None and LIMIT < before < oversized[path]:
            problems.append(
                f"{path}: grew above {LIMIT} lines ({before} -> {oversized[path]})"
            )
    return problems


def generate(root):
    paths = sorted(oversized_files(root))
    target = pathlib.Path(root) / ALLOWLIST
    body = HEADER + "".join(f"{path}\n" for path in paths)
    target.write_text(body, encoding="utf-8", newline="\n")
    print(f"size budget: wrote {len(paths)} entries to {ALLOWLIST}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="origin/master")
    parser.add_argument("--root", default=".")
    parser.add_argument(
        "--generate",
        action="store_true",
        help=f"rewrite {ALLOWLIST} from the current tree instead of checking",
    )
    args = parser.parse_args(argv)
    if args.generate:
        return generate(args.root)
    problems = violations(args.root, args.base)
    problems += ratchet_violations(args.root, args.base)
    if problems:
        for problem in problems:
            print(f"size budget: {problem}", file=sys.stderr)
        return 1
    print(
        f"size budget OK: no new or newly-crossed file over {LIMIT} lines, "
        f"no listed file grew, {ALLOWLIST} is current"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
