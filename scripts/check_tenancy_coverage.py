#!/usr/bin/env python3
"""Guard: every concrete model has a row in the tenancy matrix (RBAC R0-4).

The multi-tenant RBAC plan needs to know, for every model, how a row reaches
its league (the tenant path) and whether the row is public. This check keeps
`scripts/tenancy_matrix.txt` complete over all models, so a new model cannot
land without someone deciding that.

Rules:

- Walk `**/models.py` and `**/models/*.py` (nested apps such as
  `league_manager/chat_agent/` and a `models/` package included), skipping
  `tests/`, `migrations/`, `node_modules/` and virtualenvs. Parse with `ast`;
  a class is a concrete model when it derives (directly or through a class in
  the same file) from `models.Model` / `Model` and is not `abstract = True`.
- Matrix line: `app.Model | tenant path | visibility  # reason`.
  Tenant path: `league`, `gameday__league`, `derived:slt`, `assignment`,
  `global`. Visibility: `public`, `non-public`, `mixed:<field>`.
- Fails: a model with no row, a row with no model, a malformed row, a
  duplicate row, and a `non-public`/`mixed` model whose tenant path is
  `global` without a `# reason`.
- Known limits: only classes written as `models.Model`/`Model` (directly or
  via a class in the same file) are seen, and models outside `models.py` /
  `models/` are not.
- Raw SQL (`connection.cursor()`, `.raw(`, `RawSQL`) outside `migrations/`
  and test code is limited to the two allowlisted files below.

Stdlib only (the always-on `scope_coverage` CircleCI job has no project deps).

Run locally with:  python3 scripts/check_tenancy_coverage.py --root .
"""

from __future__ import annotations

import argparse
import ast
from pathlib import Path
import re
import sys

DEFAULT_MATRIX = Path(__file__).resolve().parent / "tenancy_matrix.txt"
TENANT_PATHS = ("league", "gameday__league", "derived:slt", "assignment", "global")
SKIP_DIRS = {
    "tests",
    "test",
    "migrations",
    "node_modules",
    "venv",
    ".venv",
    ".git",
    "site-packages",
    "__pycache__",
}
# repo-relative file -> why raw SQL is accepted there
RAW_SQL_ALLOWLIST = {
    "league_manager/middleware/db_guard.py": "db_guard.py:79",
    "league_manager/management/commands/reset_demo_database.py": (
        "reset_demo_database.py:59"
    ),
}
RAW_SQL_PATTERNS = (
    re.compile(r"\bconnections?(?:\[[^\]]*\])?\.cursor\s*\("),
    re.compile(r"\.raw\s*\("),
    re.compile(r"\bRawSQL\b"),
)
MODEL_BASES = {"models.Model", "Model", "django.db.models.Model"}


def _skipped(rel: Path) -> bool:
    return any(part in SKIP_DIRS for part in rel.parts[:-1])


def model_files(root: Path) -> list[Path]:
    found = []
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root)
        if _skipped(rel):
            continue
        if path.name == "models.py" or path.parent.name == "models":
            if path.name != "__init__.py" or path.parent.name == "models":
                found.append(path)
    return found


def _is_abstract(cls: ast.ClassDef) -> bool:
    for node in cls.body:
        if isinstance(node, ast.ClassDef) and node.name == "Meta":
            for stmt in node.body:
                targets = (
                    stmt.targets
                    if isinstance(stmt, ast.Assign)
                    else [stmt.target] if isinstance(stmt, ast.AnnAssign) else []
                )
                value = getattr(stmt, "value", None)
                if (
                    any(getattr(t, "id", "") == "abstract" for t in targets)
                    and isinstance(value, ast.Constant)
                    and value.value is True
                ):
                    return True
    return False


def concrete_models(tree: ast.Module) -> list[str]:
    classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
    memo: dict[str, bool] = {}

    def is_model(name: str, seen: frozenset = frozenset()) -> bool:
        if name in memo:
            return memo[name]
        if name in seen or name not in classes:
            return False
        result = False
        for base in classes[name].bases:
            text = ast.unparse(base)
            if text in MODEL_BASES or (
                text in classes and is_model(text, seen | {name})
            ):
                result = True
        memo[name] = result
        return result

    return [
        name
        for name, cls in classes.items()
        if is_model(name) and not _is_abstract(cls)
    ]


def app_label(root: Path, path: Path) -> str:
    """Django app label: the nearest enclosing directory with an `apps.py`
    (`league_manager/chat_agent/models.py` -> league_manager, because
    chat_agent is not an installed app); without one, the package directory
    (`access/models/grant.py` -> access)."""
    rel = path.relative_to(root)
    parts = list(rel.parts[:-1])
    if parts and parts[-1] == "models":
        parts = parts[:-1]
    for i in range(len(parts), 0, -1):
        if (root.joinpath(*parts[:i]) / "apps.py").exists():
            return parts[i - 1]
    return parts[-1] if parts else ""


def collect_models(root: Path) -> set[str]:
    models = set()
    for path in model_files(root):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        label = app_label(root, path)
        models.update(f"{label}.{name}" for name in concrete_models(tree))
    return models


def parse_matrix(text: str) -> tuple[dict[str, tuple[str, str, str]], list[str]]:
    rows: dict[str, tuple[str, str, str]] = {}
    errors: list[str] = []
    for number, raw in enumerate(text.splitlines(), 1):
        body, _, comment = raw.partition("#")
        body = body.strip()
        if not body:
            continue
        cells = [c.strip() for c in body.split("|")]
        if len(cells) != 3:
            errors.append(f"matrix line {number}: expected 'model | path | visibility'")
            continue
        model, path, visibility = cells
        if path not in TENANT_PATHS:
            errors.append(f"matrix line {number}: unknown tenant path '{path}'")
        if not (
            visibility in ("public", "non-public")
            or re.fullmatch(r"mixed:[A-Za-z_][A-Za-z0-9_]*", visibility)
        ):
            errors.append(f"matrix line {number}: bad visibility '{visibility}'")
        if model in rows:
            errors.append(f"matrix line {number}: duplicate row for {model}")
        rows[model] = (path, visibility, comment.strip())
    return rows, errors


def check_matrix(models: set[str], rows: dict) -> list[str]:
    errors = []
    for model in sorted(models - rows.keys()):
        errors.append(f"model {model} has no row in the tenancy matrix")
    for model in sorted(rows.keys() - models):
        errors.append(f"stale matrix row: {model} is not a model any more")
    for model, (path, visibility, reason) in sorted(rows.items()):
        if path == "global" and visibility != "public" and not reason:
            errors.append(
                f"{model}: {visibility} model with tenant path 'global' needs a "
                "'# reason'"
            )
    return errors


def check_raw_sql(root: Path) -> list[str]:
    errors = []
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root)
        if _skipped(rel) or path.name == "conftest.py" or path.name.startswith("test_"):
            continue
        if path.name.endswith("_test.py"):
            continue
        key = rel.as_posix()
        if key in RAW_SQL_ALLOWLIST or key == "scripts/check_tenancy_coverage.py":
            continue
        for number, line in enumerate(
            path.read_text(encoding="utf-8", errors="replace").splitlines(), 1
        ):
            code = line.split("#", 1)[0]
            if any(p.search(code) for p in RAW_SQL_PATTERNS):
                errors.append(
                    f"raw SQL outside migrations at {key}:{number} "
                    f"(allowed: {', '.join(sorted(RAW_SQL_ALLOWLIST.values()))})"
                )
    return errors


def run(root: Path, matrix: Path) -> list[str]:
    rows, errors = parse_matrix(matrix.read_text(encoding="utf-8"))
    errors += check_matrix(collect_models(root), rows)
    errors += check_raw_sql(root)
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--matrix", type=Path, default=DEFAULT_MATRIX)
    args = parser.parse_args(argv)
    errors = run(args.root.resolve(), args.matrix)
    for error in errors:
        print(f"FAIL: {error}")
    if errors:
        print(f"{len(errors)} tenancy coverage problem(s)")
        return 1
    print("tenancy coverage OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
