#!/usr/bin/env python3
"""No changed Python function may newly reach radon grade E (N4 gate G, #2729).

Diff-scoped. For every changed or new Python source file, each function's
cyclomatic complexity (radon) at HEAD is compared with the base version of the
same function:

* a function at grade E or F (complexity >= 31) fails when its base version
  was below E, or did not exist;
* a function that was already at E or F fails only when its complexity grew;
* anything below E passes.

"The same function" is the same qualified name (``Class.method``) in the base
version of the same file. When the file holds no such function at the base
(a module split moved it), the base versions of the other changed files are
searched, so a function moved verbatim is not judged as new.

Migrations, tests and ``node_modules`` are excluded. radon is pinned in the
``test`` extras of pyproject.toml; CI installs the same pin.

Usage::

    python3 scripts/check_complexity_budget.py --base origin/master [--root .]
"""

from __future__ import annotations

import argparse
import pathlib
import subprocess
import sys

from radon.complexity import cc_rank, cc_visit
from radon.visitors import Class

FAIL_RANKS = {"E", "F"}
EXCLUDED_PARTS = {"tests", "__tests__", "migrations", "node_modules"}


def git(root, *args):
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=False
    )


def is_python_source(path):
    p = pathlib.PurePosixPath(path)
    if p.suffix != ".py" or EXCLUDED_PARTS.intersection(p.parts):
        return False
    return not p.name.startswith("test_") and p.name not in {"conftest.py", "tests.py"}


def resolve_base(root, base):
    result = git(root, "merge-base", base, "HEAD")
    if result.returncode == 0 and result.stdout.strip():
        return result.stdout.strip()
    return base


def changed_files(root, base):
    tracked = git(root, "diff", "--name-only", base).stdout.splitlines()
    untracked = git(
        root, "ls-files", "--others", "--exclude-standard"
    ).stdout.splitlines()
    return sorted(set(tracked) | set(untracked))


def head_source(root, path):
    target = pathlib.Path(root) / path
    if not target.is_file():
        return None
    return target.read_text(encoding="utf-8", errors="replace")


def base_source(root, revision, path):
    result = git(root, "show", f"{revision}:{path}")
    if result.returncode != 0:
        return None
    return result.stdout


def complexities(source):
    """Map qualified function name -> cyclomatic complexity.

    Unparsable source yields nothing: a syntax error is the test suite's job.
    """
    try:
        blocks = cc_visit(source)
    except SyntaxError:
        return {}
    found = {}
    for block in blocks:
        functions = block.methods if isinstance(block, Class) else [block]
        for function in functions:
            found[function.fullname] = function.complexity
    return found


def base_complexity(name, path, base_index):
    if name in base_index.get(path, {}):
        return base_index[path][name]
    matches = [funcs[name] for funcs in base_index.values() if name in funcs]
    return matches[0] if len(matches) == 1 else None


def violations(root, base):
    merge_base = resolve_base(root, base)
    paths = [path for path in changed_files(root, merge_base) if is_python_source(path)]
    base_index = {}
    for path in paths:
        source = base_source(root, merge_base, path)
        if source is not None:
            base_index[path] = complexities(source)
    problems = []
    for path in paths:
        source = head_source(root, path)
        if source is None:
            continue
        for name, score in complexities(source).items():
            rank = cc_rank(score)
            if rank not in FAIL_RANKS:
                continue
            before = base_complexity(name, path, base_index)
            if before is None or cc_rank(before) not in FAIL_RANKS:
                was = "new" if before is None else f"{cc_rank(before)} ({before})"
                problems.append(f"{path}: {name} reached {rank} ({score}), was {was}")
            elif score > before:
                problems.append(
                    f"{path}: {name} got more complex at {rank} ({before} -> {score})"
                )
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="origin/master")
    parser.add_argument("--root", default=".")
    args = parser.parse_args(argv)
    problems = violations(args.root, args.base)
    if problems:
        for problem in problems:
            print(f"complexity budget: {problem}", file=sys.stderr)
        return 1
    print("complexity budget OK: no changed function newly at radon grade E or F")
    return 0


if __name__ == "__main__":
    sys.exit(main())
