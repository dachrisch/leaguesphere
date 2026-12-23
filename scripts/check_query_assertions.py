#!/usr/bin/env python3
"""Static, diff-scoped gate: DB-touching tests must assert query counts.

Usage::

    python3 scripts/check_query_assertions.py --base origin/master [--root .]
                                              [--global] [--report-only]

Stdlib only. ``--global`` is implemented and tested but inert until the cutoff
sentinel (``scripts/query_assertion_global_cutoff.txt``) holds a reached ISO
date instead of ``PENDING``. ``--report-only`` never exits non-zero.
"""

from __future__ import annotations

import argparse
import ast
import datetime
import pathlib
import subprocess
import sys

CUTOFF_FILE = "scripts/query_assertion_global_cutoff.txt"
EXEMPT_MARKER = "query-assertion-exempt"
DB_FIXTURES = {
    "db",
    "django_db",
    "transactional_db",
    "client",
    "django_assert_num_queries",
    "assert_num_queries",
}
ASSERT_NAMES = {"assertNumQueries", "django_assert_num_queries", "assert_num_queries"}
ASSERT_FIXTURES = {
    "assertNumQueries",
    "django_assert_num_queries",
    "assert_num_queries",
}
HTTP_VERBS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}


def git(root, *args):
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=False
    )


def merge_base(root, base):
    result = git(root, "merge-base", base, "HEAD")
    if result.returncode == 0:
        return result.stdout.strip()
    print(f"git merge-base {base} HEAD failed; treating {base} as the base")
    return base


def collect_files(root, base, whole_tree=False):
    """Changed Python files (tracked diff + untracked), or every tracked one."""
    if whole_tree:
        return sorted(git(root, "ls-files", "--", "*.py").stdout.splitlines())
    paths = set()
    # A deleted file has no test left to check.
    diff = git(
        root, "diff", "--name-only", "--diff-filter=d", merge_base(root, base), "--"
    )
    if diff.returncode == 0:
        paths.update(diff.stdout.splitlines())
    untracked = git(root, "ls-files", "--others", "--exclude-standard", "--", "*.py")
    paths.update(untracked.stdout.splitlines())
    return sorted(path for path in paths if path.endswith(".py"))


def is_test_file(path):
    parts = pathlib.PurePosixPath(path).parts
    name = parts[-1] if parts else ""
    return (
        "tests" in parts
        or name.startswith("test_")
        or name.endswith("_test.py")
        or name == "tests.py"
    )


def call_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def walk_body(node):
    """Walk statements below ``node``, never descending into nested defs."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        yield child
        yield from walk_body(child)


def test_functions(tree):
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("test_"):
                yield node, ()
        elif isinstance(node, ast.ClassDef):
            for child in node.body:
                if isinstance(
                    child, (ast.FunctionDef, ast.AsyncFunctionDef)
                ) and child.name.startswith("test_"):
                    yield child, node.bases


def is_testcase(bases):
    for base in bases:
        name = call_name(base)
        if "TestCase" in name and "SimpleTestCase" not in name:
            return True
    return False


def is_django_db_decorator(node):
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Attribute):
        return node.attr.startswith("django_db")
    return False


def is_db_touching(fn, bases):
    for arg in list(fn.args.args) + list(fn.args.kwonlyargs):
        if arg.arg in DB_FIXTURES:
            return True
    for decorator in fn.decorator_list:
        if is_django_db_decorator(decorator):
            return True
    if is_testcase(bases):
        return True
    for node in walk_body(fn):
        if isinstance(node, ast.Attribute) and node.attr == "objects":
            return True
        if not isinstance(node, ast.Call):
            continue
        name = call_name(node.func)
        if name in ASSERT_NAMES:
            return True
        if isinstance(node.func, ast.Name) and node.func.id == "Client":
            return True
        if isinstance(node.func, ast.Attribute) and node.func.attr == "Client":
            return True
        func = node.func
        if (
            isinstance(func, ast.Attribute)
            and func.attr in HTTP_VERBS
            and isinstance(func.value, ast.Attribute)
            and func.value.attr == "client"
            and isinstance(func.value.value, ast.Name)
            and func.value.value.id == "self"
        ):
            return True
    return False


def has_assertion(fn):
    for node in walk_body(fn):
        if not isinstance(node, ast.Call):
            continue
        name = call_name(node.func)
        if name == "assertNumQueries" and isinstance(node.func, ast.Attribute):
            return True
        if isinstance(node.func, ast.Name) and name in ASSERT_FIXTURES:
            return True
    return False


def comment_reason(fn, lines):
    index = fn.lineno - 2
    if index < 0 or index >= len(lines):
        return None
    line = lines[index]
    if len(line) - len(line.lstrip()) != fn.col_offset:
        return None
    stripped = line.strip()
    if not stripped.startswith("#"):
        return None
    text = stripped[1:].strip()
    if not text.startswith(EXEMPT_MARKER + ":"):
        return None
    return text.split(":", 1)[1].strip()


def decorator_reason(fn):
    for decorator in fn.decorator_list:
        if not isinstance(decorator, ast.Call):
            continue
        if call_name(decorator.func) != "query_assertion_exempt":
            continue
        if not decorator.args:
            return "empty", ""
        reason = decorator.args[0]
        if isinstance(reason, ast.Constant) and isinstance(reason.value, str):
            value = reason.value.strip()
            return ("reason", value) if value else ("empty", "")
        return "nonliteral", ""
    return "none", ""


def exemption_status(fn, lines):
    comment = comment_reason(fn, lines)
    if comment is not None:
        return ("reason", comment) if comment else ("empty", "")
    return decorator_reason(fn)


def cutoff_status(root, today):
    path = root / CUTOFF_FILE
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        return "invalid", f"cutoff file missing or unreadable ({exc})"
    if value == "PENDING":
        return (
            "pending",
            "global gate cutoff is PENDING; the coordinator must record a date",
        )
    try:
        date = datetime.date.fromisoformat(value)
    except ValueError:
        return "invalid", f"cutoff must be PENDING or an ISO date, got {value!r}"
    if date > today:
        return "future", f"cutoff {value} is in the future (today {today})"
    return "ok", f"cutoff {value} reached"


def run(root, base, whole_tree=False, report_only=False, today=None):
    if whole_tree and not report_only:
        state, message = cutoff_status(root, today or datetime.date.today())
        if state != "ok":
            return f"Query assertion gate blocked: {message}", 1
    paths = collect_files(root, base, whole_tree)
    in_scope = db_touch = asserted = exempted = 0
    notes, problems = [], []
    for path in paths:
        if not is_test_file(path):
            continue
        in_scope += 1
        try:
            source = (root / path).read_text(encoding="utf-8")
        except OSError as exc:
            problems.append(f"{path}: cannot read ({exc})")
            continue
        try:
            tree = ast.parse(source)
        except SyntaxError as exc:
            problems.append(f"{path}: unparseable ({exc})")
            continue
        lines = source.splitlines()
        for fn, bases in test_functions(tree):
            qualified = next(
                (
                    f"{node.name}.{fn.name}"
                    for node in tree.body
                    if isinstance(node, ast.ClassDef) and fn in node.body
                ),
                fn.name,
            )
            state, reason = exemption_status(fn, lines)
            if state == "empty":
                problems.append(f"{path}:{fn.lineno} empty exemption reason")
            elif state == "nonliteral":
                problems.append(f"{path}:{fn.lineno} non-literal exemption reason")
            elif state == "reason":
                exempted += 1
                notes.append(f"EXEMPT {path}:{fn.lineno} {qualified}: {reason}")
            elif is_db_touching(fn, bases):
                db_touch += 1
                if has_assertion(fn):
                    asserted += 1
                else:
                    problems.append(
                        f"{path}::{qualified} DB-touching without a query assertion"
                    )
    summary = (
        f"{in_scope} in scope, {db_touch} DB-touching, "
        f"{asserted} asserted, {exempted} exempted"
    )
    return "\n".join([summary, *notes, *problems]), (
        0 if report_only or not problems else 1
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="origin/master")
    parser.add_argument("--root", default=".")
    parser.add_argument("--global", dest="whole_tree", action="store_true")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args(argv)
    text, code = run(
        pathlib.Path(args.root).resolve(),
        args.base,
        args.whole_tree,
        args.report_only,
    )
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
