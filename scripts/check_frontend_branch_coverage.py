#!/usr/bin/env python3
"""Fail a diff when any changed JS/TS function has an uncovered branch.

Phase 4 (#2540) adds `packages/ls-client` and migrates seven frontends to it.
vitest's v8 provider gives 100% thresholds to the package, but an app-wide
threshold would fail on untouched code. This gate judges only functions the
diff created or changed, using the v8/istanbul JSON the app's own coverage run
produced. It mirrors `scripts/check_branch_coverage.py` (Phase 1, Python).

Stdlib only — CircleCI node executors have no uv and no Python packages.

    python3 scripts/check_frontend_branch_coverage.py \
        --coverage share/coverage/coverage-final.json \
        --base origin/master --shard share

    # before a move, verify the original functions reached 100%:
    python3 scripts/check_frontend_branch_coverage.py \
        --coverage coverage-original.json --base HEAD \
        --require-file share/src/lib/api.ts --require-function snapshotUrl

A `// pragma: no branch -- reason` (or `/* ... */`) comment on a branch line
suppresses that branch; a pragma without an inline reason fails the gate.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import sys

# Each frontend app is owned by exactly one shard, mirroring the CircleCI jobs.
OWNERS = (
    (("share",), "share"),
    (("journey_dashboard",), "journey-dashboard"),
    (("passcheck",), "passcheck"),
    (("gameday_designer",), "gameday-designer"),
    (("liveticker",), "liveticker"),
    (("scorecard_v2",), "scorecard-v2"),
    (("scorecard",), "scorecard"),
)
PACKAGE_PREFIX = "packages/ls-client/"
SHARD_ALIASES = {
    "journey": "journey-dashboard",
    "journey_dashboard": "journey-dashboard",
    "designer": "gameday-designer",
    "gameday_designer": "gameday-designer",
    "scorecard_v2": "scorecard-v2",
}
EXTENSIONS = (".ts", ".tsx", ".js", ".jsx")
PRAGMA = re.compile(r"pragma:\s*(no branch|no cover)\b(?P<reason>.*)$", re.I)
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def git(root, *args):
    """Run git without raising; callers inspect returncode."""
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=False
    )


def merge_base(root, base):
    """Fall back to the literal base when it is not a resolvable ref."""
    result = git(root, "merge-base", base, "HEAD")
    if result.returncode == 0:
        return result.stdout.strip()
    print(f"git merge-base {base} HEAD failed; treating {base} as the base")
    return base


def changed_files(root, base):
    """Return (tracked changes, untracked new files) as sets of paths."""
    diff = git(root, "diff", "--name-only", base, "--")
    changed = set()
    if diff.returncode == 0:
        changed.update(diff.stdout.splitlines())
    else:
        print(f"git diff --name-only {base} failed; using untracked files only")
    untracked = git(root, "ls-files", "--others", "--exclude-standard")
    new = set()
    if untracked.returncode == 0:
        new.update(untracked.stdout.splitlines())
    return changed, new


def is_ignored(path):
    """Tests and build configs are not judged (they are the judges)."""
    name = path.rsplit("/", 1)[-1]
    return (
        "__tests__/" in path
        or name.endswith(
            (".test.ts", ".test.tsx", ".test.js", ".test.jsx", ".spec.ts", ".spec.js")
        )
        # Kept-verbatim migration backs are frozen and deleted in Layer 10;
        # their coverage is proven by the dual-back characterization tests.
        or name.endswith((".legacy.ts", ".legacy.tsx", ".legacy.js", ".legacy.jsx"))
        or name.startswith(("vitest.config", "vite.config", "eslint.config"))
        or name in ("setupTests.ts", "setupTests.js")
    )


def owner_for(path):
    """Map a repo-relative path to its CircleCI frontend shard."""
    if path.startswith(PACKAGE_PREFIX):
        return "ls-client"
    top = path.split("/", 1)[0]
    for prefixes, shard in OWNERS:
        if top in prefixes:
            return shard
    return None


def normalize_shard(shard):
    """Accept app names, CircleCI `run-*` parameters and legacy aliases."""
    name = shard[4:] if shard.startswith("run-") else shard
    return SHARD_ALIASES.get(name, name.replace("_", "-"))


def added_lines(root, base, path):
    """Line numbers added by the diff (unified=0, so no context lines)."""
    result = git(root, "diff", "--unified=0", base, "--", path)
    lines = set()
    current = 0
    for line in result.stdout.splitlines():
        header = HUNK.match(line)
        if header:
            current = int(header.group(1))
        elif line.startswith("+") and not line.startswith("+++"):
            lines.add(current)
            current += 1
    return lines


def load_coverage(path):
    """Raw vitest v8 JSON -> {repo-relative path: file coverage object}."""
    if not path.is_file():
        print(f"coverage JSON not found: {path}")
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        print(f"invalid coverage JSON: {error}")
        return None
    if not isinstance(data, dict):
        print("invalid coverage JSON: expected an object keyed by file path")
        return None
    return data


def relative_path(key, root):
    """Normalise absolute coverage keys to repo-relative paths."""
    candidate = pathlib.Path(key)
    if candidate.is_absolute():
        try:
            return candidate.resolve().relative_to(root).as_posix()
        except ValueError:
            return key
    return key


def pragma_lines(text):
    """Map line numbers that carry a valid/invalid pragma to their text."""
    found = {}
    for number, line in enumerate(text.splitlines(), 1):
        match = PRAGMA.search(line)
        if match:
            found[number] = match.group("reason").strip()
    return found


def check_pragmas(path, text):
    ok = True
    for number, reason in pragma_lines(text).items():
        if reason.startswith("--") and reason[2:].strip():
            print(f"{path}:{number}: pragma -- {reason[2:].strip()}")
        else:
            print(f"{path}:{number}: pragma without inline reason (add '-- reason')")
            ok = False
    return ok


def function_span(fn):
    """Whole function span: v8's `loc`, not the declaration-only `decl`.

    Branch locations live inside function bodies, so `decl` would attribute
    nothing and silently pass a function with uncovered branches.
    """
    span = fn.get("loc") or fn.get("decl") or {}
    start = span.get("start", {}).get("line", 0)
    end = span.get("end", {}).get("line", start)
    return start, end


def missing_branches(fn_id, fn, file_coverage, pragmas):
    """Uncovered branch ids attributed to a function by line containment."""
    start, end = function_span(fn)
    missing = []
    counts = file_coverage.get("b", {})
    for branch_id, branch in file_coverage.get("branchMap", {}).items():
        line = branch.get("loc", {}).get("start", {}).get("line", 0)
        if not (start <= line <= end) or line in pragmas:
            continue
        entries = counts.get(branch_id, [])
        if isinstance(entries, list) and any(count == 0 for count in entries):
            missing.append((branch_id, line))
    return missing


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--coverage", required=True, help="vitest v8 coverage-final.json"
    )
    parser.add_argument("--base", default="origin/master", help="base ref or SHA")
    parser.add_argument("--shard", default="", help="only judge this shard's files")
    parser.add_argument("--root", default=".", help="repository root (default: cwd)")
    parser.add_argument("--require-file", action="append", default=[])
    parser.add_argument("--require-function", action="append", default=[])
    args = parser.parse_args(argv)

    root = pathlib.Path(args.root).resolve()
    coverage = load_coverage(pathlib.Path(args.coverage))
    if coverage is None:
        return 1

    base = merge_base(root, args.base)
    changed, new = changed_files(root, base)
    forced = set(args.require_file)
    shard = normalize_shard(args.shard)

    failed = False
    scoped = 0
    for key, file_coverage in coverage.items():
        path = relative_path(key, root)
        if not path.endswith(EXTENSIONS) or is_ignored(path):
            continue
        if args.require_file and path not in args.require_file:
            continue
        owner = owner_for(path)
        if owner is None:
            if path in changed or path in new or path in forced:
                print(
                    f"{path}: unmapped changed frontend file -- add an ownership mapping"
                )
                failed = True
            continue
        if shard and owner != shard:
            continue
        if path not in changed and path not in new and path not in forced:
            continue
        source = root / path
        if not source.is_file():
            continue  # deleted file
        text = source.read_text(encoding="utf-8")
        if not check_pragmas(path, text):
            failed = True
        pragmas = pragma_lines(text)
        all_functions = path in new or path in forced
        added = set() if all_functions else added_lines(root, base, path)
        for fn_id, fn in file_coverage.get("fnMap", {}).items():
            if args.require_function and fn.get("name") not in args.require_function:
                continue
            start, end = function_span(fn)
            if not all_functions and not any(start <= line <= end for line in added):
                continue
            scoped += 1
            for branch_id, line in missing_branches(fn_id, fn, file_coverage, pragmas):
                failed = True
                print(
                    f"{path}: {fn.get('name', '<anonymous>')}: "
                    f"missing branch {branch_id} at line {line}"
                )

    print(f"{scoped} functions in scope, {len(coverage)} coverage files")
    return 1 if failed else 0


if __name__ == "__main__":  # pragma: no cover -- CLI entrypoint tested via subprocess
    sys.exit(main())
