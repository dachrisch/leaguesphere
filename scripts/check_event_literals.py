#!/usr/bin/env python3
"""Keep event names in the vocabulary: no new event-name literal in app code.

N5 gate G8 (Phase 8, dachrisch/leaguesphere#2730). The sport definition
(``gameevents/sport/*.json``, ``events``) owns every event's stable ``code``,
its stored ``wire`` name and its display ``label``. Code reads them from the
vocabulary modules instead of spelling them:

* backend: ``gameevents/service/vocabulary.py`` (V1);
* frontends: ``packages/ls-client/src/vocabulary.ts`` (V2, generated).

The gate is diff-scoped: it fails when a line the diff adds or changes holds a
string literal whose whole value is a vocabulary wire name or label, outside

* the vocabulary modules (with ls-client's pinned ``vocabulary.contract.ts``)
  and the sport definition;
* tests (``tests/``, ``__tests__/``, ``testdata/``, ``test_*.py``,
  ``*_test.py``, ``conftest.py``, ``*.test.*``, ``*.spec.*``);
* migrations, which replay historical data;
* test tooling the plan leaves alone (``scripts/equivalence/``,
  ``hardening/``) and build output (``static/``, ``dist/``, ``build/``).

Comments are not literals. A literal that is not the event (a heading that
happens to read like a label) is allowed by a reviewed pragma on its line::

    title = "Spiel beendet"  # event-literal: allow -- screen title, not the row

The reason after ``--`` is required. The diff runs from the merge base to the
working tree, so committed and uncommitted changes to tracked files count;
an untracked file counts once it is added. Stdlib only.

Usage::

    python3 scripts/check_event_literals.py --base origin/master [--root .]
"""

from __future__ import annotations

import argparse
import ast
import io
import json
import pathlib
import re
import subprocess
import sys
import tokenize

SPORT_DIR = "gameevents/sport"
VOCABULARY_MODULES = {
    "gameevents/service/vocabulary.py",
    "packages/ls-client/src/vocabulary.ts",
    # V2's pinned copy of the mapping the generated module must reproduce.
    "packages/ls-client/src/vocabulary.contract.ts",
}
EXEMPT_PREFIXES = (f"{SPORT_DIR}/", "scripts/equivalence/")
EXEMPT_PARTS = {
    "tests",
    "__tests__",
    "testdata",
    "migrations",
    "hardening",
    "node_modules",
    "static",
    "dist",
    "build",
}
PY_SUFFIXES = {".py"}
JS_SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}
PRAGMA = re.compile(r"event-literal:\s*allow\s*--\s*\S")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def git(root, *args):
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=False
    )


def load_vocabulary(root):
    """Map every wire name and label of every sport definition to its code."""
    vocabulary = {}
    for definition in sorted((pathlib.Path(root) / SPORT_DIR).glob("*.json")):
        data = json.loads(definition.read_text(encoding="utf-8"))
        for event in data.get("events", []):
            for key in ("wire", "label"):
                vocabulary.setdefault(event[key], event["code"])
    return vocabulary


def is_checked(path):
    """True for app source the gate judges; see the module docstring."""
    p = pathlib.PurePosixPath(path)
    if p.suffix not in PY_SUFFIXES | JS_SUFFIXES:
        return False
    if path in VOCABULARY_MODULES or path.startswith(EXEMPT_PREFIXES):
        return False
    if EXEMPT_PARTS.intersection(p.parts[:-1]):
        return False
    name = p.name
    if name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py":
        return False
    return ".test." not in name and ".spec." not in name


def added_lines(diff_text):
    """``{path: {line, ...}}`` of the lines a ``git diff -U0`` adds."""
    added = {}
    path = None
    line = 0
    for raw in diff_text.splitlines():
        if raw.startswith("+++ "):
            target = raw[4:]
            path = target[2:] if target.startswith("b/") else None
            continue
        match = HUNK.match(raw)
        if match:
            line = int(match.group(1))
            continue
        if path is None or raw.startswith("---"):
            continue
        if raw.startswith("+"):
            added.setdefault(path, set()).add(line)
            line += 1
        elif raw.startswith(" "):
            line += 1
    return added


def python_literals(text):
    """``(line, value)`` of every plain string literal in Python source."""
    found = []
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError):
        return found
    for token in tokens:
        prefix = re.match(r"[A-Za-z]*", token.string).group().lower()
        if token.type != tokenize.STRING or set(prefix) & {"b", "f", "t"}:
            continue
        found.append((token.start[0], ast.literal_eval(token.string)))
    return found


REGEX_PRECEDERS = set("(,=:[!&|?{};+-*%~^")


def js_literals(text):
    """``(line, value)`` of every quoted or plain template string in JS/TS.

    A small scanner, not a parser: it skips comments and regular expressions,
    reads ``'…'``/``"…"`` up to the end of their line and templates without
    ``${…}``. JSX text is not a literal and is not reported.
    """
    found = []
    i = 0
    line = 1
    n = len(text)
    last = ""  # last significant character, to tell a regex from a division
    while i < n:
        ch = text[i]
        if ch == "\n":
            line += 1
            i += 1
            continue
        if ch in " \t\r":
            i += 1
            continue
        if text.startswith("//", i):
            end = text.find("\n", i)
            i = n if end == -1 else end
            continue
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            end = n if end == -1 else end + 2
            line += text.count("\n", i, end)
            i = end
            continue
        if ch in "'\"":
            start_line = line
            j = i + 1
            value = []
            while j < n and text[j] != ch and text[j] != "\n":
                if text[j] == "\\" and j + 1 < n:
                    value.append(text[j : j + 2])
                    j += 2
                    continue
                value.append(text[j])
                j += 1
            if j < n and text[j] == ch:
                found.append((start_line, "".join(value)))
                j += 1
            i = j
            last = ch
            continue
        if ch == "`":
            start_line = line
            j = i + 1
            depth = 0
            interpolated = False
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == "\n":
                    line += 1
                if depth == 0 and text[j] == "`":
                    break
                if text.startswith("${", j):
                    interpolated = True
                    depth += 1
                    j += 2
                    continue
                if depth and text[j] == "}":
                    depth -= 1
                j += 1
            if not interpolated:
                found.append((start_line, text[i + 1 : j]))
            i = j + 1
            last = "`"
            continue
        if ch == "/" and (last == "" or last in REGEX_PRECEDERS):
            j = i + 1
            in_class = False
            while j < n and text[j] != "\n":
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == "[":
                    in_class = True
                elif text[j] == "]":
                    in_class = False
                elif text[j] == "/" and not in_class:
                    break
                j += 1
            i = j + 1
            last = "/"
            continue
        last = ch
        i += 1
    return found


def literals_of(path, text):
    if pathlib.PurePosixPath(path).suffix in PY_SUFFIXES:
        return python_literals(text)
    return js_literals(text)


def findings_for(path, text, lines, vocabulary):
    """The forbidden literals of one file on the given (added) lines."""
    source = text.splitlines()
    findings = []
    for number, value in literals_of(path, text):
        if number not in lines or value not in vocabulary:
            continue
        if number <= len(source) and PRAGMA.search(source[number - 1]):
            continue
        findings.append((path, number, value, vocabulary[value]))
    return findings


def resolve_base(root, base):
    result = git(root, "merge-base", base, "HEAD")
    if result.returncode == 0 and result.stdout.strip():
        return result.stdout.strip()
    return base


def check(root, base):
    root = pathlib.Path(root)
    vocabulary = load_vocabulary(root)
    if not vocabulary:
        print(f"check_event_literals: no events in {SPORT_DIR}/*.json", file=sys.stderr)
        return 1
    diff = git(
        root, "diff", "-U0", "--no-color", "--no-renames", resolve_base(root, base)
    )
    if diff.returncode != 0:
        print(f"check_event_literals: git diff failed: {diff.stderr}", file=sys.stderr)
        return 1
    findings = []
    for path, lines in sorted(added_lines(diff.stdout).items()):
        if not is_checked(path):
            continue
        text = (root / path).read_text(encoding="utf-8", errors="replace")
        findings.extend(findings_for(path, text, lines, vocabulary))
    for path, number, value, code in findings:
        print(
            f"{path}:{number}: {value!r} is the event {code!r}; read it from the"
            " vocabulary (ls-client WIRE/LABEL, gameevents.service.vocabulary)",
            file=sys.stderr,
        )
    if findings:
        print(
            f"check_event_literals: {len(findings)} new event-name literal(s)."
            " A literal that is not the event takes"
            " `event-literal: allow -- <reason>` on its line.",
            file=sys.stderr,
        )
        return 1
    print(
        f"check_event_literals OK: no new event-name literal"
        f" ({len(vocabulary)} wire names and labels)"
    )
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="origin/master")
    parser.add_argument("--root", default=".")
    args = parser.parse_args(argv)
    return check(args.root, args.base)


if __name__ == "__main__":
    sys.exit(main())
