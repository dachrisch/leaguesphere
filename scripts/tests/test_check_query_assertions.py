"""Tests for scripts/check_query_assertions.py (diff-scoped query gate).

The gate is stdlib-only and static. These tests pin every branch: test-file
scope, DB-touch evidence, accepted assertions, reasoned exemptions (including
empty reasons), nested helpers, git scope selection, and the PENDING cutoff.
"""

from __future__ import annotations

import ast
import datetime
import importlib.util
import subprocess
import textwrap
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_query_assertions.py"


@pytest.fixture()
def gate():
    spec = importlib.util.spec_from_file_location("check_query_assertions", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def repo(tmp_path):
    for args in (
        ["git", "init", "-q"],
        ["git", "config", "user.email", "test@example.invalid"],
        ["git", "config", "user.name", "Test"],
    ):
        subprocess.run(args, cwd=tmp_path, check=True, capture_output=True)
    return tmp_path


def write(repo, rel, source):
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(source), encoding="utf-8")
    return path


def run_file(gate, repo, source, rel="tests/test_example.py", **kwargs):
    write(repo, rel, source)
    return gate.run(repo, "origin/master", **kwargs)


def test_db_touching_testcase_without_assertion_fails(gate, repo):
    report, code = run_file(
        gate,
        repo,
        """
        from django.test import TestCase

        class ThingTests(TestCase):
            def test_list(self):
                self.client.get("/api/things/")
        """,
    )
    assert code == 1
    assert "tests/test_example.py::ThingTests.test_list" in report
    assert "1 in scope, 1 DB-touching" in report


def test_module_level_db_fixture_without_assertion_fails(gate, repo):
    report, code = run_file(
        gate,
        repo,
        """
        def test_thing(db):
            assert True
        """,
    )
    assert code == 1
    assert "::test_thing" in report


def test_django_db_decorator_without_assertion_fails(gate, repo):
    report, code = run_file(
        gate,
        repo,
        """
        import pytest

        @pytest.mark.django_db
        def test_thing():
            assert True
        """,
    )
    assert code == 1
    assert "::test_thing" in report


@pytest.mark.parametrize(
    "assertion",
    [
        "with self.assertNumQueries(1):\n                pass",
        "with assertNumQueries(1):\n                pass",
        "with django_assert_num_queries(1):\n                pass",
        "with assert_num_queries(1):\n                pass",
    ],
)
def test_accepted_assertion_forms_pass(gate, repo, assertion):
    source = (
        "from django.test import TestCase\n\n"
        "class ThingTests(TestCase):\n"
        "    def test_list(self):\n"
        f"        {assertion}\n"
        '        self.client.get("/api/things/")\n'
    )
    report, code = run_file(gate, repo, source)
    assert code == 0, report
    assert "1 in scope, 1 DB-touching, 1 asserted" in report


def test_nested_helper_assertion_does_not_satisfy_test(gate, repo):
    report, code = run_file(
        gate,
        repo,
        """
        from django.test import TestCase

        class ThingTests(TestCase):
            def test_list(self):
                def helper():
                    with self.assertNumQueries(1):
                        pass
                helper()
                self.client.get("/api/things/")
        """,
    )
    assert code == 1
    assert "::ThingTests.test_list" in report


def test_commented_reason_exemption_passes_and_prints(gate, repo):
    report, code = run_file(
        gate,
        repo,
        """
        from django.test import TestCase

        class ThingTests(TestCase):
            # query-assertion-exempt: read-only health probe, one cached query
            def test_health(self):
                self.client.get("/health/")
        """,
    )
    assert code == 0, report
    assert "exempted" in report
    assert "read-only health probe, one cached query" in report


def test_decorator_reason_exemption_passes_and_prints(gate, repo):
    report, code = run_file(
        gate,
        repo,
        """
        from django.test import TestCase
        import pytest

        class ThingTests(TestCase):
            @pytest.mark.query_assertion_exempt("flaky third-party count")
            def test_health(self):
                self.client.get("/health/")
        """,
    )
    assert code == 0, report
    assert "flaky third-party count" in report


def test_empty_comment_reason_fails(gate, repo):
    report, code = run_file(
        gate,
        repo,
        """
        from django.test import TestCase

        class ThingTests(TestCase):
            # query-assertion-exempt:
            def test_health(self):
                self.client.get("/health/")
        """,
    )
    assert code == 1
    assert "empty exemption reason" in report


def test_empty_decorator_reason_fails(gate, repo):
    report, code = run_file(
        gate,
        repo,
        """
        from django.test import TestCase
        import pytest

        class ThingTests(TestCase):
            @pytest.mark.query_assertion_exempt("")
            def test_health(self):
                self.client.get("/health/")
        """,
    )
    assert code == 1
    assert "empty exemption reason" in report


def test_non_literal_decorator_reason_fails(gate, repo):
    report, code = run_file(
        gate,
        repo,
        """
        from django.test import TestCase
        import pytest

        REASON = "nope"

        class ThingTests(TestCase):
            @pytest.mark.query_assertion_exempt(REASON)
            def test_health(self):
                self.client.get("/health/")
        """,
    )
    assert code == 1
    assert "non-literal exemption reason" in report


def test_skip_query_check_is_not_an_exemption(gate, repo):
    report, code = run_file(
        gate,
        repo,
        """
        from django.test import TestCase
        import pytest

        class ThingTests(TestCase):
            @pytest.mark.skip_query_check
            def test_health(self):
                self.client.get("/health/")
        """,
    )
    assert code == 1
    assert "::ThingTests.test_health" in report


def test_simple_testcase_and_pure_helper_ignored(gate, repo):
    report, code = run_file(
        gate,
        repo,
        """
        from django.test import SimpleTestCase

        class PureTests(SimpleTestCase):
            def test_pure(self):
                assert 1 + 1 == 2

        def helper():
            return 42
        """,
    )
    assert code == 0, report
    assert "1 in scope, 0 DB-touching" in report


def test_non_test_file_ignored(gate, repo):
    report, code = run_file(
        gate,
        repo,
        """
        from django.test import TestCase

        class ThingTests(TestCase):
            def test_list(self):
                self.client.get("/api/things/")
        """,
        rel="services/helpers.py",
    )
    assert code == 0, report
    assert "0 in scope" in report


@pytest.mark.parametrize(
    "rel",
    ["tests/test_a.py", "a_test.py", "test_a.py", "tests.py", "pkg/tests/test_a.py"],
)
def test_test_file_scope_patterns(gate, repo, rel):
    report, _ = run_file(gate, repo, "def test_a(db):\n    pass\n", rel=rel)
    assert "1 in scope" in report, report


def test_unparseable_file_fails_with_path(gate, repo):
    write(repo, "tests/test_broken.py", "def test_a(:\n")
    report, code = gate.run(repo, "origin/master")
    assert code == 1
    assert "tests/test_broken.py" in report
    assert "unparseable (invalid syntax" in report


def test_report_only_never_fails_on_unparseable_file(gate, repo):
    write(repo, "tests/test_broken.py", "def test_a(:\n")
    report, code = gate.run(repo, "origin/master", report_only=True)
    assert code == 0
    assert "tests/test_broken.py" in report


def test_tracked_and_untracked_changed_files_are_selected(gate, repo):
    write(repo, "tests/test_committed.py", "def test_a(db):\n    pass\n")
    write(repo, "tests/test_untracked.py", "def test_b(db):\n    pass\n")
    write(repo, "tests/helper.py", "def helper():\n    pass\n")
    for args in (
        ["git", "add", "tests/test_committed.py", "tests/helper.py"],
        ["git", "commit", "-qm", "add test"],
        ["git", "branch", "base"],
    ):
        subprocess.run(args, cwd=repo, check=True, capture_output=True)
    paths = gate.collect_files(repo, "base")
    assert "tests/test_untracked.py" in paths
    assert "tests/helper.py" not in paths
    assert "tests/test_committed.py" not in paths  # unchanged vs merge-base


def test_merge_base_fallback_includes_untracked(gate, repo):
    write(repo, "tests/test_untracked.py", "def test_b(db):\n    pass\n")
    paths = gate.collect_files(repo, "no-such-base")
    assert paths == ["tests/test_untracked.py"]


def test_global_selects_all_tracked_python_files(gate, repo):
    write(repo, "tests/test_tracked.py", "def test_a(db):\n    pass\n")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    write(repo, "tests/test_untracked.py", "def test_b(db):\n    pass\n")
    paths = gate.collect_files(repo, "origin/master", whole_tree=True)
    assert paths == ["tests/test_tracked.py"]


@pytest.mark.parametrize(
    "content,expected",
    [
        ("PENDING\n", "pending"),
        ("2026-99-99\n", "invalid"),
        ("2040-01-01\n", "future"),
        ("2026-01-01\n", "ok"),
    ],
)
def test_cutoff_states(gate, repo, content, expected):
    write(repo, "scripts/query_assertion_global_cutoff.txt", content)
    state, _ = gate.cutoff_status(repo, datetime.date(2026, 12, 1))
    assert state == expected


def test_missing_cutoff_file_is_invalid(gate, repo):
    state, message = gate.cutoff_status(repo, datetime.date(2026, 12, 1))
    assert state == "invalid"
    assert "cutoff" in message


@pytest.mark.parametrize("content", ["PENDING\n", "2026-99-99\n", "2040-01-01\n"])
def test_global_refuses_bad_cutoff(gate, repo, content):
    write(repo, "scripts/query_assertion_global_cutoff.txt", content)
    write(repo, "tests/test_a.py", "def test_a(db):\n    pass\n")
    report, code = gate.run(
        repo,
        "origin/master",
        whole_tree=True,
        today=datetime.date(2026, 12, 1),
    )
    assert code == 1, report
    assert "cutoff" in report.lower()


def test_global_with_past_cutoff_runs(gate, repo):
    write(repo, "scripts/query_assertion_global_cutoff.txt", "2026-01-01\n")
    write(repo, "tests/test_a.py", "def test_a(db):\n    pass\n")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    report, code = gate.run(
        repo,
        "origin/master",
        whole_tree=True,
        today=datetime.date(2026, 12, 1),
    )
    assert code == 1  # unasserted test, not the cutoff
    assert "cutoff" not in report.lower()


def test_report_only_ignores_cutoff(gate, repo):
    write(repo, "scripts/query_assertion_global_cutoff.txt", "PENDING\n")
    write(repo, "tests/test_a.py", "def test_a(db):\n    pass\n")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    report, code = gate.run(repo, "origin/master", whole_tree=True, report_only=True)
    assert code == 0, report
    assert "1 in scope" in report


def test_read_error_is_reported(gate, repo, monkeypatch):
    (repo / "tests" / "test_dir.py").mkdir(parents=True)
    monkeypatch.setattr(
        gate, "collect_files", lambda *args, **kwargs: ["tests/test_dir.py"]
    )
    report, code = gate.run(repo, "origin/master")
    assert code == 1
    assert "cannot read" in report


def test_main_returns_gate_result(gate, repo, capsys):
    write(repo, "tests/test_a.py", "def test_a(db):\n    pass\n")
    code = gate.main(["--root", str(repo), "--base", "origin/master"])
    assert code == 1
    assert "1 in scope" in capsys.readouterr().out


def test_call_name_handles_non_name_nodes(gate):
    assert gate.call_name(ast.Constant(1)) == ""


def test_class_non_test_members_ignored(gate, repo):
    report, code = run_file(
        gate,
        repo,
        """
        from django.test import TestCase

        class ThingTests(TestCase):
            def helper(self):
                pass

            def test_ok(self):
                with assertNumQueries(1):
                    self.client.get("/")
        """,
    )
    assert code == 0, report
    assert "1 in scope, 1 DB-touching, 1 asserted" in report


@pytest.mark.parametrize(
    "body,expected_code",
    [
        ("Team.objects.filter(pk=1)", 1),
        ('print("x")', 0),
        ("assertNumQueries(1)", 0),
        ("Client()", 1),
        ("api.Client()", 1),
        ('self.client.get("/")', 1),
        ('print("x")\n    print("y")', 0),
    ],
)
def test_body_evidence_branches(gate, repo, body, expected_code):
    report, code = run_file(gate, repo, f"def test_x():\n    {body}\n")
    assert code == expected_code, report


def test_django_db_call_decorator_is_db_evidence(gate, repo):
    report, code = run_file(
        gate,
        repo,
        """
        import pytest

        @pytest.mark.django_db(transaction=True)
        def test_x():
            assert True
        """,
    )
    assert code == 1, report


def test_bare_name_decorator_is_not_django_db_evidence(gate, repo):
    report, code = run_file(
        gate,
        repo,
        """
        @django_db
        def test_x():
            self.client.get("/")
        """,
    )
    assert code == 1, report
    assert "::test_x" in report


def test_ordinary_comment_is_not_an_exemption(gate, repo):
    report, code = run_file(
        gate,
        repo,
        """
        class ThingTests(TestCase):
            # an ordinary comment, not an exemption
            def test_x(self):
                self.client.get("/")
        """,
    )
    assert code == 1, report
    assert "exemption reason" not in report


def test_unrelated_call_decorator_is_not_an_exemption(gate, repo):
    report, code = run_file(
        gate,
        repo,
        """
        import pytest

        @pytest.mark.skipif(True, reason="later")
        def test_x(db):
            assert True
        """,
    )
    assert code == 1, report
    assert "exemption reason" not in report


def test_exemption_decorator_without_arguments_fails(gate, repo):
    report, code = run_file(
        gate,
        repo,
        """
        import pytest

        @pytest.mark.query_assertion_exempt()
        def test_x(db):
            assert True
        """,
    )
    assert code == 1, report
    assert "empty exemption reason" in report


def test_deleted_test_file_is_not_read(gate, repo):
    old = write(repo, "tests/test_gone.py", "def test_a():\n    pass\n")
    for args in (["add", "-A"], ["commit", "-qm", "add"], ["branch", "base"]):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
    old.unlink()

    report, code = gate.run(repo, "base")

    assert code == 0, report
    assert "0 in scope" in report
