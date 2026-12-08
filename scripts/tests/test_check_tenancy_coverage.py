"""Tests for scripts/check_tenancy_coverage.py (RBAC R0-4), on fixture trees."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_tenancy_coverage.py"
REPO = SCRIPT.parents[1]
spec = importlib.util.spec_from_file_location("check_tenancy_coverage", SCRIPT)
checker = importlib.util.module_from_spec(spec)
sys.modules["check_tenancy_coverage"] = checker
spec.loader.exec_module(checker)

MODEL = "from django.db import models\n\n\nclass {name}(models.Model):\n    pass\n"


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def matrix(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "matrix.txt"
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def root(tmp_path):
    tree = tmp_path / "tree"
    write(tree, "alpha/models.py", MODEL.format(name="Thing"))
    return tree


def test_listed_model_passes(root, tmp_path):
    assert checker.run(root, matrix(tmp_path, "alpha.Thing | league | public\n")) == []


def test_unlisted_model_fails(root, tmp_path):
    errors = checker.run(root, matrix(tmp_path, "# nothing\n"))
    assert errors == ["model alpha.Thing has no row in the tenancy matrix"]


def test_stale_row_fails(root, tmp_path):
    text = "alpha.Thing | league | public\nalpha.Gone | league | public\n"
    errors = checker.run(root, matrix(tmp_path, text))
    assert len(errors) == 1 and "stale matrix row: alpha.Gone" in errors[0]


def test_nested_models_py_found(root, tmp_path):
    write(root, "outer/apps.py", "")
    write(root, "outer/inner/models.py", MODEL.format(name="Deep"))
    assert "outer.Deep" in checker.collect_models(root)


def test_nested_dir_without_apps_py_uses_own_name(root):
    write(root, "outer/inner/models.py", MODEL.format(name="Deep"))
    assert "inner.Deep" in checker.collect_models(root)


def test_models_package_found(root, tmp_path):
    write(root, "access/models/__init__.py", "")
    write(root, "access/models/grant.py", MODEL.format(name="Grant"))
    assert "access.Grant" in checker.collect_models(root)


def test_abstract_and_non_models_ignored(root):
    write(
        root,
        "beta/models.py",
        "from django.db import models\n\n\n"
        "class Base(models.Model):\n    class Meta:\n        abstract = True\n\n\n"
        "class Child(Base):\n    pass\n\n\n"
        "class Ann(models.Model):\n    class Meta:\n        abstract: bool = True\n\n\n"
        "class QS(models.QuerySet):\n    pass\n\n\n"
        "class Plain:\n    pass\n",
    )
    assert checker.collect_models(root) == {"alpha.Thing", "beta.Child"}


def test_tests_and_migrations_dirs_skipped(root):
    write(root, "alpha/tests/models.py", MODEL.format(name="Fake"))
    write(root, "alpha/migrations/models.py", MODEL.format(name="Fake2"))
    assert checker.collect_models(root) == {"alpha.Thing"}


@pytest.mark.parametrize("visibility", ["non-public", "mixed:status"])
def test_global_non_public_needs_reason(root, tmp_path, visibility):
    errors = checker.run(
        root, matrix(tmp_path, f"alpha.Thing | global | {visibility}\n")
    )
    assert len(errors) == 1 and "needs a '# reason'" in errors[0]
    ok = matrix(tmp_path, f"alpha.Thing | global | {visibility}  # per-user\n")
    assert checker.run(root, ok) == []


def test_global_public_needs_no_reason(root, tmp_path):
    assert checker.run(root, matrix(tmp_path, "alpha.Thing | global | public\n")) == []


@pytest.mark.parametrize(
    "line",
    [
        "alpha.Thing | nowhere | public",
        "alpha.Thing | league | secret",
        "alpha.Thing | league",
    ],
)
def test_malformed_rows_fail(root, tmp_path, line):
    assert checker.run(root, matrix(tmp_path, line + "\n"))


def test_duplicate_row_fails(root, tmp_path):
    text = "alpha.Thing | league | public\nalpha.Thing | global | public\n"
    errors = checker.run(root, matrix(tmp_path, text))
    assert any("duplicate" in e for e in errors)


@pytest.mark.parametrize(
    "code",
    [
        "with connection.cursor() as c:\n    pass\n",
        "Thing.objects.raw('select 1')\n",
        "x = RawSQL('1', [])\n",
        "connections['default'].cursor()\n",
    ],
)
def test_raw_sql_outside_allowlist_fails(root, code):
    write(root, "alpha/views.py", code)
    errors = checker.check_raw_sql(root)
    assert len(errors) == 1 and "alpha/views.py:1" in errors[0]


def test_raw_sql_allowlisted_sites_and_migrations_pass(root):
    for rel in checker.RAW_SQL_ALLOWLIST:
        write(root, rel, "with connection.cursor() as c:\n    pass\n")
    write(root, "alpha/migrations/0001.py", "connection.cursor()\n")
    write(root, "alpha/tests/test_x.py", "connection.cursor()\n")
    write(root, "alpha/conftest.py", "connection.cursor()\n")
    assert checker.check_raw_sql(root) == []


def test_allowlist_is_exactly_the_two_planned_sites():
    assert sorted(checker.RAW_SQL_ALLOWLIST.values()) == [
        "db_guard.py:79",
        "reset_demo_database.py:59",
    ]


def test_real_repository_is_covered():
    assert checker.run(REPO, checker.DEFAULT_MATRIX) == []


def test_main_ok_and_failing(root, tmp_path, capsys):
    good = matrix(tmp_path, "alpha.Thing | league | public\n")
    assert checker.main(["--root", str(root), "--matrix", str(good)]) == 0
    assert "tenancy coverage OK" in capsys.readouterr().out
    bad = matrix(tmp_path, "# empty\n")
    assert checker.main(["--root", str(root), "--matrix", str(bad)]) == 1
    out = capsys.readouterr().out
    assert "FAIL: model alpha.Thing" in out and "1 tenancy coverage" in out


def test_non_model_py_files_and_suffix_tests_ignored(root):
    write(root, "alpha/views.py", "x = 1\n")
    write(root, "alpha/thing_test.py", "connection.cursor()\n")
    assert checker.collect_models(root) == {"alpha.Thing"}
    assert checker.check_raw_sql(root) == []


def test_models_inheriting_through_a_chain_and_cycles(root):
    write(
        root,
        "gamma/models.py",
        "from django.db import models\n\n\n"
        "class A(B):\n    pass\n\n\n"
        "class B(A):\n    pass\n\n\n"
        "class Mid(models.Model):\n    pass\n\n\n"
        "class Leaf(Mid):\n    pass\n",
    )
    assert checker.collect_models(root) == {"alpha.Thing", "gamma.Mid", "gamma.Leaf"}
