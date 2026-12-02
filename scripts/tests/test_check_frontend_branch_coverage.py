"""Tests for scripts/check_frontend_branch_coverage.py (Phase 4, #2540).

The gate judges only changed/new JS/TS functions against vitest v8 JSON.
These tests use synthetic coverage and git responses so they need no node or
database; the stdlib runner is invoked with --confcutdir=scripts/tests locally.
"""

import importlib.util
import json
import os

import pytest

SCRIPT = os.path.join(
    os.path.dirname(__file__), "..", "check_frontend_branch_coverage.py"
)


@pytest.fixture()
def gate():
    spec = importlib.util.spec_from_file_location(
        "check_frontend_branch_coverage", SCRIPT
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def payload(path, functions):
    """functions: [(name, start, end, [(branch_id, line, counts), ...])]."""
    fn_map = {}
    branch_map = {}
    counts = {}
    for index, (name, start, end, branches) in enumerate(functions):
        fn_map[str(index)] = {
            "name": name,
            # v8 gives both: `decl` is the declaration head, `loc` the body.
            "decl": {"start": {"line": start}, "end": {"line": start}},
            "loc": {"start": {"line": start}, "end": {"line": end}},
        }
        for branch_id, line, values in branches:
            branch_map[str(branch_id)] = {"loc": {"start": {"line": line}}}
            counts[str(branch_id)] = values
    return {str(path): {"fnMap": fn_map, "branchMap": branch_map, "b": counts}}


@pytest.fixture()
def repo(tmp_path, monkeypatch, gate):
    """A tiny repo skeleton with one share source file and its coverage JSON."""
    source = tmp_path / "share" / "src" / "lib" / "api.ts"
    source.parent.mkdir(parents=True)
    source.write_text("export function one() { return 1; }\n", encoding="utf-8")
    coverage = tmp_path / "coverage-final.json"
    monkeypatch.setattr(
        gate, "changed_files", lambda root, base: ({"share/src/lib/api.ts"}, set())
    )
    monkeypatch.setattr(gate, "added_lines", lambda root, base, path: {1})
    return tmp_path, source, coverage


def write_coverage(coverage, data):
    coverage.write_text(json.dumps(data), encoding="utf-8")


def run(gate, repo, *extra):
    root, _, coverage = repo
    return gate.main(
        ["--coverage", str(coverage), "--base", "HEAD", "--root", str(root), *extra]
    )


def test_discovery_helpers(gate):
    assert gate.owner_for("share/src/lib/api.ts") == "share"
    assert gate.owner_for("journey_dashboard/src/utils/api.ts") == "journey-dashboard"
    assert gate.owner_for("scorecard_v2/src/api/client.ts") == "scorecard-v2"
    assert gate.owner_for("scorecard/src/actions/utils/api.js") == "scorecard"
    assert gate.owner_for("packages/ls-client/src/http.ts") == "ls-client"
    assert gate.owner_for("random/thing.ts") is None
    assert gate.normalize_shard("run-designer") == "gameday-designer"
    assert gate.normalize_shard("journey_dashboard") == "journey-dashboard"
    assert gate.is_ignored("share/src/__tests__/api.test.ts")
    assert gate.is_ignored("share/vitest.config.ts")
    assert gate.is_ignored("share/src/lib/api.legacy.ts")
    assert not gate.is_ignored("share/src/lib/api.ts")
    assert (
        gate.relative_path(
            str(gate.pathlib.Path("/repo/share/a.ts")), gate.pathlib.Path("/repo")
        )
        == "share/a.ts"
    )


def test_function_span_prefers_whole_body_loc(gate):
    fn = {
        "decl": {"start": {"line": 20}, "end": {"line": 20}},
        "loc": {"start": {"line": 20}, "end": {"line": 60}},
    }
    assert gate.function_span(fn) == (20, 60)
    assert gate.function_span({"decl": {"start": {"line": 3}, "end": {"line": 3}}}) == (
        3,
        3,
    )
    assert gate.function_span({}) == (0, 0)


def test_merge_base_success_and_fallback(gate, monkeypatch, tmp_path):
    monkeypatch.setattr(
        gate,
        "git",
        lambda *a, **k: type("R", (), {"returncode": 0, "stdout": "abc123\n"})(),
    )
    assert gate.merge_base(tmp_path, "HEAD") == "abc123"
    monkeypatch.setattr(
        gate, "git", lambda *a, **k: type("R", (), {"returncode": 1, "stdout": ""})()
    )
    assert gate.merge_base(tmp_path, "HEAD") == "HEAD"


def result(code, stdout=""):
    return type("R", (), {"returncode": code, "stdout": stdout})()


def test_changed_files_success_and_git_failures(gate, monkeypatch, tmp_path):
    answers = iter(
        [
            result(0, "share/src/lib/api.ts\n"),
            result(0, "share/src/lib/new.ts\n"),
            result(1),
            result(1),
            result(0, ""),
        ]
    )
    monkeypatch.setattr(gate, "git", lambda *a, **k: next(answers))
    assert gate.changed_files(tmp_path, "HEAD") == (
        {"share/src/lib/api.ts"},
        {"share/src/lib/new.ts"},
    )
    monkeypatch.setattr(gate, "git", lambda *a, **k: result(1))
    assert gate.changed_files(tmp_path, "HEAD") == (set(), set())


def test_added_lines_parses_zero_context_diff(gate, monkeypatch, tmp_path):
    diff = "@@ -1,2 +3,2 @@\n line\n+added\n+++ b/ignored\n@@ -8 +9 @@\n+other\n"
    monkeypatch.setattr(gate, "git", lambda *a, **k: result(0, diff))
    assert gate.added_lines(tmp_path, "HEAD", "share/a.ts") == {3, 9}
    monkeypatch.setattr(gate, "git", lambda *a, **k: result(0, ""))
    assert gate.added_lines(tmp_path, "HEAD", "share/a.ts") == set()


def test_missing_coverage_json_fails(gate, tmp_path, capsys):
    assert (
        gate.main(
            ["--coverage", str(tmp_path / "absent.json"), "--root", str(tmp_path)]
        )
        == 1
    )
    assert "coverage JSON not found" in capsys.readouterr().out


def test_invalid_coverage_json_fails(gate, tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("[1,2]", encoding="utf-8")
    assert gate.main(["--coverage", str(bad), "--root", str(tmp_path)]) == 1


def test_fully_covered_changed_function_passes(gate, repo, capsys):
    _, _, coverage = repo
    write_coverage(
        coverage,
        payload("share/src/lib/api.ts", [("one", 1, 3, [(0, 2, [1, 1])])]),
    )
    assert run(gate, repo, "--shard", "share") == 0
    assert "1 functions in scope" in capsys.readouterr().out


def test_uncovered_branch_in_changed_function_fails(gate, repo, capsys):
    _, _, coverage = repo
    write_coverage(
        coverage,
        payload("share/src/lib/api.ts", [("one", 1, 3, [(0, 2, [1, 0])])]),
    )
    assert run(gate, repo) == 1
    assert "missing branch 0 at line 2" in capsys.readouterr().out


def test_unchanged_function_is_not_scoped(gate, repo, monkeypatch, capsys):
    _, source, coverage = repo
    monkeypatch.setattr(gate, "added_lines", lambda root, base, path: {3})
    source.write_text(
        "function two() { return 2; }\nexport function one() { return 1; }\n",
        encoding="utf-8",
    )
    write_coverage(
        coverage,
        payload(
            "share/src/lib/api.ts",
            [
                ("one", 2, 4, [(0, 3, [1, 0])]),
                ("two", 1, 1, [(1, 1, [1, 0])]),
            ],
        ),
    )
    assert run(gate, repo) == 1
    out = capsys.readouterr().out
    assert "missing branch 0 at line 3" in out
    assert "missing branch 1" not in out


def test_new_file_scopes_every_function(gate, repo, monkeypatch, capsys):
    _, _, coverage = repo
    monkeypatch.setattr(
        gate, "changed_files", lambda root, base: (set(), {"share/src/lib/api.ts"})
    )
    write_coverage(
        coverage,
        payload("share/src/lib/api.ts", [("one", 1, 3, [(0, 2, [1, 0])])]),
    )
    assert run(gate, repo) == 1
    assert "missing branch 0" in capsys.readouterr().out


def test_other_shard_skips_the_file(gate, repo, capsys):
    _, _, coverage = repo
    write_coverage(
        coverage,
        payload("share/src/lib/api.ts", [("one", 1, 3, [(0, 2, [1, 0])])]),
    )
    assert run(gate, repo, "--shard", "passcheck") == 0
    assert "0 functions in scope" in capsys.readouterr().out


def test_unowned_changed_file_fails(gate, repo, monkeypatch, capsys):
    _, source, coverage = repo
    rogue = repo[0] / "random" / "thing.ts"
    rogue.parent.mkdir()
    rogue.write_text("export const x = 1;\n", encoding="utf-8")
    write_coverage(coverage, payload("random/thing.ts", []))
    monkeypatch.setattr(
        gate, "changed_files", lambda root, base: ({"random/thing.ts"}, set())
    )
    assert run(gate, repo) == 1
    assert "unmapped changed frontend file" in capsys.readouterr().out


@pytest.mark.parametrize(
    "comment,expected_ok,expects_output",
    [
        ("// pragma: no branch -- timing-dependent", True, "pragma --"),
        ("// pragma: no branch", False, "pragma without inline reason"),
        ("/* pragma: no cover -- generated */", True, "pragma --"),
    ],
)
def test_pragmas(gate, repo, capsys, comment, expected_ok, expects_output):
    _, source, coverage = repo
    source.write_text(
        f"export function one() {{\n  {comment}\n  return 1;\n}}\n", encoding="utf-8"
    )
    write_coverage(
        coverage,
        payload("share/src/lib/api.ts", [("one", 1, 4, [(0, 2, [1, 0])])]),
    )
    assert run(gate, repo) == (0 if expected_ok else 1)
    assert expects_output in capsys.readouterr().out


def test_require_file_and_function_overrides_scope(gate, repo, capsys):
    _, source, coverage = repo
    source.write_text(
        "function two() { return 2; }\nexport function one() { return 1; }\n",
        encoding="utf-8",
    )
    write_coverage(
        coverage,
        payload(
            "share/src/lib/api.ts",
            [
                ("one", 2, 4, [(0, 3, [1, 1])]),
                ("two", 1, 1, [(1, 1, [1, 0])]),
            ],
        ),
    )
    assert (
        run(
            gate,
            repo,
            "--require-file",
            "share/src/lib/api.ts",
            "--require-function",
            "one",
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "1 functions in scope" in out
    assert "missing branch" not in out


def test_main_skips_non_frontend_and_non_required_entries(gate, repo, capsys):
    _, _, coverage = repo
    data = payload("share/src/lib/api.ts", [("one", 1, 3, [(0, 2, [1, 1])])])
    data.update(payload("notes.py", [("n", 1, 2, [])]))
    data.update(payload("share/src/__tests__/api.test.ts", [("t", 1, 2, [])]))
    data.update(payload("share/src/other.ts", [("o", 1, 2, [])]))
    write_coverage(coverage, data)
    assert run(gate, repo, "--require-file", "share/src/lib/api.ts") == 0
    assert "1 functions in scope" in capsys.readouterr().out


def test_main_skips_unowned_unchanged_and_deleted_entries(gate, repo, monkeypatch):
    _, _, coverage = repo
    monkeypatch.setattr(
        gate,
        "changed_files",
        lambda root, base: ({"share/src/lib/api.ts", "share/src/deleted.ts"}, set()),
    )
    data = payload("share/src/lib/api.ts", [("one", 1, 3, [(0, 2, [1, 1])])])
    data.update(payload("random/other.ts", [("x", 1, 2, [(1, 1, [1, 0])])]))
    data.update(payload("share/src/unchanged.ts", [("y", 1, 2, [(2, 1, [1, 0])])]))
    data.update(payload("share/src/deleted.ts", [("z", 1, 2, [(3, 1, [1, 0])])]))
    write_coverage(coverage, data)
    assert run(gate, repo) == 0
