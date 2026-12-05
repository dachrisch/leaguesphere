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
import bisect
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


FSTRING_START = getattr(tokenize, "FSTRING_START", None)


def _plain_fstring(tokens, i):
    """The text of the f-string at ``tokens[i]``; ``None`` if it interpolates.

    Python 3.12+ splits ``f"Touchdown"`` into START, MIDDLE and END tokens; an
    f-string without a placeholder is a plain literal in disguise.
    """
    middle, end = tokens[i + 1], tokens[i + 2]
    if middle.type == tokenize.FSTRING_MIDDLE and end.type == tokenize.FSTRING_END:
        return middle.string
    return None


def python_literals(text, path="<source>"):
    """``(line, value)`` of every plain string literal in Python source.

    That includes an f-string without a placeholder. A file that does not
    tokenize is reported on stderr and yields nothing.
    """
    found = []
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError):
        print(
            f"check_event_literals: {path} does not tokenize; its literals are"
            " not checked",
            file=sys.stderr,
        )
        return found
    for i, token in enumerate(tokens):
        if token.type == FSTRING_START:
            value = _plain_fstring(tokens, i)
            if value is not None:
                found.append((token.start[0], value))
            continue
        prefix = re.match(r"[A-Za-z]*", token.string).group().lower()
        if token.type != tokenize.STRING or set(prefix) & {"b", "f", "t"}:
            continue
        found.append((token.start[0], ast.literal_eval(token.string)))
    return found


REGEX_PRECEDERS = set("(,=:[!&|?{};+-*%~^")


def _skip_comment(text, i):
    """The index after the ``//`` or ``/* */`` comment that starts at ``i``."""
    if text.startswith("//", i):
        end = text.find("\n", i)
        return len(text) if end == -1 else end
    end = text.find("*/", i + 2)
    return len(text) if end == -1 else end + 2


def _read_quoted(text, i):
    """``(end, value)`` of the ``'…'``/``"…"`` at ``i``; ``None`` if unclosed.

    A quote never spans a line, so an apostrophe in JSX text costs one line at
    most.
    """
    quote = text[i]
    j = i + 1
    while j < len(text) and text[j] not in (quote, "\n"):
        j += 2 if text[j] == "\\" else 1
    if j < len(text) and text[j] == quote:
        return j + 1, text[i + 1 : j]
    return j, None


def _read_template(text, i):
    """``(end, value)`` of the template at ``i``; ``None`` if it interpolates."""
    j = i + 1
    depth = 0
    interpolated = False
    while j < len(text) and not (depth == 0 and text[j] == "`"):
        if text[j] == "\\":
            j += 2
            continue
        if text.startswith("${", j):
            interpolated = True
            depth += 1
            j += 2
            continue
        if depth and text[j] == "}":
            depth -= 1
        j += 1
    return j + 1, None if interpolated else text[i + 1 : j]


def _skip_regex(text, i):
    """The index after the regular expression literal that starts at ``i``."""
    j = i + 1
    in_class = False
    while j < len(text) and text[j] != "\n":
        if text[j] == "\\":
            j += 2
            continue
        if text[j] == "/" and not in_class:
            break
        if text[j] in "[]":
            in_class = text[j] == "["
        j += 1
    return j + 1


def js_literals(text):
    """``(line, value)`` of every quoted or plain template string in JS/TS.

    A small scanner, not a parser: it skips comments and regular expressions,
    reads ``'…'``/``"…"`` up to the end of their line and templates without
    ``${…}``. JSX text is not a literal and is not reported.
    """
    starts = [0] + [match.end() for match in re.finditer("\n", text)]
    found = []
    i = 0
    last = ""  # last significant character, to tell a regex from a division
    while i < len(text):
        ch = text[i]
        if ch.isspace():
            i += 1
        elif text.startswith(("//", "/*"), i):
            i = _skip_comment(text, i)
        elif ch in "'\"`":
            read = _read_template if ch == "`" else _read_quoted
            end, value = read(text, i)
            if value is not None:
                found.append((bisect.bisect_right(starts, i), value))
            i, last = end, ch
        elif ch == "/" and (last == "" or last in REGEX_PRECEDERS):
            i, last = _skip_regex(text, i), "/"
        else:
            i, last = i + 1, ch
    return found


def literals_of(path, text):
    if pathlib.PurePosixPath(path).suffix in PY_SUFFIXES:
        return python_literals(text, path)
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
