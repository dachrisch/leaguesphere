#!/usr/bin/env python3
"""Fail a diff when a JS/TS branch it introduced or changed is uncovered.

Phase 4 (#2540) adds `packages/ls-client` and migrates seven frontends to it.
vitest's v8 provider gives 100% thresholds to the package, but an app-wide
threshold would fail on untouched code. This gate judges only the branches the
diff introduced or changed, using the v8/istanbul JSON the app's own coverage
run produced.

Scope (#2729, option b). A branch arm is judged when an *effective* line is
the branch's head line (its condition) or falls inside that arm's location. Effective lines are the lines the diff
added, minus
  - moved lines: lines git's moved-line detection pairs with a line removed
    elsewhere in the same diff (`--color-moved=blocks`, blocks of at least 20
    alphanumeric characters, `--color-moved-ws=allow-indentation-change`), so
    code moved verbatim into a new module, or re-indented, counts as unchanged;
  - lines with no logic of their own: blank, bracket/punctuation-only, `//`.
So a one-line call-site edit scopes the branches around that line, not the
whole function's history, while new code, copied code (nothing removed to pair
with) and edited moved lines still need 100% branch coverage. Untracked files
and `--require-file` files are judged whole.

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
    (("help_chat",), "help-chat"),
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
ANSI = re.compile(r"\x1b\[([0-9;]*)m")
# Lines that cannot hold a condition: blank, brackets/punctuation, // comments.
TRIVIAL = re.compile(r"^\s*(?:[{}()\[\];,]\s*)*$|^\s*//")
# Every moved-line colour slot is forced to magenta (SGR 35), plain adds to
# green, so the parse does not depend on the user's or CI's git colour config.
MOVED_SGR = "35"
DIFF_COLORS = (
    "color.diff.new=green",
    "color.diff.newMoved=magenta",
    "color.diff.newMovedAlternative=magenta",
    "color.diff.newMovedDimmed=magenta",
    "color.diff.newMovedAlternativeDimmed=magenta",
)


def git(root, *args):
    """Run git without raising; callers inspect returncode."""
    return subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def merge_base(root, base):
    """Fall back to the literal base when it is not a resolvable ref."""
    result = git(root, "merge-base", base, "HEAD")
    if result.returncode == 0:
        return result.stdout.strip()
    print(f"git merge-base {base} HEAD failed; treating {base} as the base")
    return base


def untracked_files(root):
    """New files git does not know yet (local runs); they are judged whole."""
    result = git(root, "ls-files", "--others", "--exclude-standard")
    return set(result.stdout.splitlines()) if result.returncode == 0 else set()


def changed_lines(root, base):
    """{path: effective added lines} for every file the diff adds lines to.

    It must be one `git diff` over the whole tree: git pairs moved lines only
    between removals and additions of the same invocation, which is what lets
    a function moved out of one file into a new module count as unchanged.
    """
    config = []
    for setting in DIFF_COLORS:
        config += ["-c", setting]
    result = git(
        root,
        *config,
        "diff",
        "--no-ext-diff",
        "-M",
        "--unified=0",
        "--color=always",
        "--color-moved=blocks",
        "--color-moved-ws=allow-indentation-change",
        "--ws-error-highlight=none",
        base,
        "--",
    )
    if result.returncode != 0:
        print(f"git diff {base} failed; only untracked files are judged")
        return {}
    return parse_diff(result.stdout)


def parse_diff(text):
    """Coloured unified=0 diff -> {path: added lines neither moved nor trivial}.

    A file whose additions are all moved or trivial maps to an empty set: it
    is still "touched" (ownership is checked) but no branch is judged.
    """
    files = {}
    lines = None
    in_header = False
    current = 0
    for raw in text.splitlines():
        plain = ANSI.sub("", raw)
        if plain.startswith("diff --git "):
            in_header, lines = True, None
            continue
        header = HUNK.match(plain)
        if header:
            in_header, current = False, int(header.group(1))
            continue
        if in_header:
            if plain.startswith("+++ b/"):
                lines = files.setdefault(plain[6:], set())
            continue
        if lines is None or not plain.startswith("+"):
            continue
        color = ANSI.match(raw)
        moved = color is not None and MOVED_SGR in color.group(1).split(";")
        if not moved and not TRIVIAL.match(plain[1:]):
            lines.add(current)
        current += 1
    return files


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


def line_span(loc):
    """(start, end) lines of an istanbul location; end defaults to start."""
    start = loc.get("start", {}).get("line", 0)
    return start, loc.get("end", {}).get("line", start)


def function_span(fn):
    """Whole function span: v8's `loc`, not the declaration-only `decl`.

    Branch locations live inside function bodies, so `decl` would attribute
    nothing and silently pass a function with uncovered branches.
    """
    return line_span(fn.get("loc") or fn.get("decl") or {})


def touches(lines, *spans):
    """True when any effective line falls inside any of the spans."""
    return any(start <= line <= end for line in lines for start, end in spans)


def judge(file_coverage, pragmas, lines, functions=()):
    """(branch arms judged, [(branch id, line, function name)] uncovered).

    `lines=None` judges every arm (new or forced file). Otherwise an arm is
    judged when an effective line is the branch's head line (its condition
    changed: every arm is judged) or falls inside the arm's own location
    (code inside that arm changed). Editing one arm of `a ? x : y` therefore
    does not drag in the untested other arm. An arm whose location is empty
    (istanbul's implicit `else`) is judged by the head line alone; an arm with
    no location entry at all falls back to the whole branch span. As before,
    only branches inside a (selected) function count.
    """
    spans = [
        (function_span(fn), fn.get("name") or "<anonymous>")
        for fn in file_coverage.get("fnMap", {}).values()
        if not functions or fn.get("name") in functions
    ]
    counts = file_coverage.get("b", {})
    judged = 0
    missing = []
    for branch_id, branch in file_coverage.get("branchMap", {}).items():
        loc = branch.get("loc", {})
        span = line_span(loc)
        owners = [fn for fn in spans if fn[0][0] <= span[0] <= fn[0][1]]
        if not owners or span[0] in pragmas:
            continue
        entries = counts.get(branch_id, [])
        if not isinstance(entries, list):
            continue
        locations = branch.get("locations") or []
        uncovered = False
        head = span[0]
        for index, count in enumerate(entries):
            arm = line_span(locations[index]) if index < len(locations) else span
            if arm[0] == 0:
                arm = (head, head)
            if lines is not None and head not in lines and not touches(lines, arm):
                continue
            judged += 1
            uncovered = uncovered or count == 0
        if uncovered:
            # Name the innermost function, the one a reader would open.
            name = min(owners, key=lambda fn: fn[0][1] - fn[0][0])[1]
            missing.append((branch_id, span[0], name))
    return judged, missing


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
    changed = changed_lines(root, base)
    new = untracked_files(root)
    forced = set(args.require_file)
    shard = normalize_shard(args.shard)

    failed = False
    judged = 0
    for key, file_coverage in coverage.items():
        path = relative_path(key, root)
        if not path.endswith(EXTENSIONS) or is_ignored(path):
            continue
        if forced and path not in forced:
            continue
        touched = path in changed or path in new or path in forced
        owner = owner_for(path)
        if owner is None:
            if touched:
                print(
                    f"{path}: unmapped changed frontend file -- add an ownership mapping"
                )
                failed = True
            continue
        if (shard and owner != shard) or not touched:
            continue
        source = root / path
        if not source.is_file():
            continue  # deleted file
        text = source.read_text(encoding="utf-8")
        if not check_pragmas(path, text):
            failed = True
        whole = path in new or path in forced
        count, missing = judge(
            file_coverage,
            pragma_lines(text),
            None if whole else changed[path],
            args.require_function,
        )
        judged += count
        for branch_id, line, name in missing:
            failed = True
            print(f"{path}: {name}: missing branch {branch_id} at line {line}")

    print(f"{judged} branch arms in scope, {len(coverage)} coverage files")
    return 1 if failed else 0


if __name__ == "__main__":  # pragma: no cover -- CLI entrypoint tested via subprocess
    sys.exit(main())
