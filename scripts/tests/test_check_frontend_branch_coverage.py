"""Tests for scripts/check_frontend_branch_coverage.py (Phase 4 #2540, #2729).

The gate judges only the JS/TS branches a diff introduced or changed, against
vitest v8 JSON. The unit tests below use synthetic coverage and git answers;
the scoping tests (#2729 option b) build real git repositories under tmp_path,
because moved-line detection is git's own and must be exercised end to end.
"""

import importlib.util
import json
import os
import subprocess

import pytest

SCRIPT = os.path.join(
    os.path.dirname(__file__), "..", "check_frontend_branch_coverage.py"
)
API = "share/src/lib/api.ts"


@pytest.fixture()
def gate():
    spec = importlib.util.spec_from_file_location(
        "check_frontend_branch_coverage", SCRIPT
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def payload(path, functions):
    """functions: [(name, start, end, [(branch_id, line, counts), ...])].

    Each branch spans one line and has no per-arm locations, the shape most
    unit tests need; `branch()` builds the multi-line v8 shape.
    """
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


def span(start, end):
    return {"start": {"line": start}, "end": {"line": end}}


def result(code, stdout=""):
    return type("R", (), {"returncode": code, "stdout": stdout})()


@pytest.fixture()
def repo(tmp_path, monkeypatch, gate):
    """A tiny repo skeleton with one share source file and its coverage JSON."""
    source = tmp_path / "share" / "src" / "lib" / "api.ts"
    source.parent.mkdir(parents=True)
    source.write_text("export function one() { return 1; }\n", encoding="utf-8")
    coverage = tmp_path / "coverage-final.json"
    monkeypatch.setattr(gate, "changed_lines", lambda root, base: {API: {2}})
    monkeypatch.setattr(gate, "untracked_files", lambda root: set())
    return tmp_path, source, coverage


def write_coverage(coverage, data):
    coverage.write_text(json.dumps(data), encoding="utf-8")


def run(gate, repo, *extra):
    root, _, coverage = repo
    return gate.main(
        ["--coverage", str(coverage), "--base", "HEAD", "--root", str(root), *extra]
    )


# --- helpers -----------------------------------------------------------------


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
    monkeypatch.setattr(gate, "git", lambda *a, **k: result(0, "abc123\n"))
    assert gate.merge_base(tmp_path, "HEAD") == "abc123"
    monkeypatch.setattr(gate, "git", lambda *a, **k: result(1))
    assert gate.merge_base(tmp_path, "HEAD") == "HEAD"


def test_untracked_files_success_and_failure(gate, monkeypatch, tmp_path):
    monkeypatch.setattr(gate, "git", lambda *a, **k: result(0, "share/new.ts\n"))
    assert gate.untracked_files(tmp_path) == {"share/new.ts"}
    monkeypatch.setattr(gate, "git", lambda *a, **k: result(1))
    assert gate.untracked_files(tmp_path) == set()


def test_changed_lines_forces_colours_and_tolerates_git_failure(
    gate, monkeypatch, tmp_path, capsys
):
    seen = []

    def fake(root, *args):
        seen.append(args)
        return result(1)

    monkeypatch.setattr(gate, "git", fake)
    assert gate.changed_lines(tmp_path, "HEAD") == {}
    assert "git diff HEAD failed" in capsys.readouterr().out
    args = seen[0]
    assert "--color-moved=blocks" in args
    assert "--color-moved-ws=allow-indentation-change" in args
    assert "color.diff.newMoved=magenta" in args


GREEN = "\x1b[32m"
MAGENTA = "\x1b[35m"
RESET = "\x1b[m"


def test_parse_diff_drops_moved_and_trivial_lines(gate):
    diff = "\n".join(
        [
            "\x1b[1mdiff --git a/share/a.ts b/share/a.ts\x1b[m",
            "\x1b[1m--- a/share/a.ts\x1b[m",
            "\x1b[1m+++ b/share/a.ts\x1b[m",
            "\x1b[36m@@ -1,2 +3,6 @@\x1b[m",
            "\x1b[1;35m-  moved away\x1b[m",
            f"{GREEN}+const added = x ?? 1;{RESET}",
            f"{MAGENTA}+  if (ruleMovedHereVerbatim) {{{RESET}",
            f"{GREEN}+  }});{RESET}",
            f"{GREEN}+{RESET}",
            f"{GREEN}+  // just a comment{RESET}",
            f"{GREEN}+++counter;{RESET}",  # an added line `++counter;`
            "diff --git a/share/gone.ts b/share/gone.ts",
            "deleted file mode 100644",
            "--- a/share/gone.ts",
            "+++ /dev/null",
            "@@ -1 +0,0 @@",
            "-export const gone = 1;",
            "diff --git a/share/old.ts b/share/renamed.ts",
            "similarity index 100%",
            "rename from share/old.ts",
            "rename to share/renamed.ts",
            "diff --git a/share/b.ts b/share/b.ts",
            "--- a/share/b.ts",
            "+++ b/share/b.ts",
            "@@ -0,0 +1 @@",
            "+plain = uncoloured;",
        ]
    )
    assert gate.parse_diff(diff) == {"share/a.ts": {3, 8}, "share/b.ts": {1}}


def test_judge_scopes_arms_by_effective_lines(gate):
    coverage = {
        "fnMap": {
            "0": {"name": "outer", "loc": span(1, 40)},
            "1": {"name": "inner", "loc": span(10, 20)},
            "2": {"name": "skipped", "loc": span(50, 60)},
        },
        "branchMap": {
            # if/else at 12 with arms 12-14 and 15-18, else arm uncovered
            "0": {"loc": span(12, 18), "locations": [span(12, 14), span(15, 18)]},
            # module-level branch outside every function: never judged
            "1": {"loc": span(45, 46)},
            # pragma line
            "2": {"loc": span(30, 31)},
            # malformed counts
            "3": {"loc": span(32, 32)},
            # more counts than locations: missing arms fall back to loc
            "4": {"loc": span(35, 36), "locations": []},
            # vitest's real `if` shape: the implicit else has an empty location
            "5": {
                "loc": span(38, 39),
                "locations": [span(38, 39), {"start": {}, "end": {}}],
            },
        },
        "b": {
            "0": [3, 0],
            "1": [0],
            "2": [0],
            "3": {"x": 0},
            "4": [1, 0],
            "5": [5, 0],
        },
    }
    pragmas = {30: "-- reason"}
    # an edit in the covered arm does not scope the untested sibling arm
    assert gate.judge(coverage, pragmas, {13}) == (1, [])
    # an edit inside the untested arm does
    assert gate.judge(coverage, pragmas, {16}) == (1, [("0", 12, "inner")])
    # an edit on the head line (the condition) judges every arm
    assert gate.judge(coverage, pragmas, {12}) == (2, [("0", 12, "inner")])
    # line 36 only touches branch 4
    assert gate.judge(coverage, pragmas, {36}) == (2, [("4", 35, "outer")])
    # no effective line near any branch
    assert gate.judge(coverage, pragmas, {5}) == (0, [])
    # implicit else: an edit in the body leaves it alone, the condition does not
    assert gate.judge(coverage, pragmas, {39}) == (1, [])
    assert gate.judge(coverage, pragmas, {38}) == (2, [("5", 38, "outer")])
    # whole-file judging, restricted to selected functions
    assert gate.judge(coverage, pragmas, None, ["skipped"]) == (0, [])
    assert gate.judge(coverage, pragmas, None) == (
        6,
        [("0", 12, "inner"), ("4", 35, "outer"), ("5", 38, "outer")],
    )


# --- main() with synthetic git answers ----------------------------------------


def test_missing_coverage_json_fails(gate, tmp_path, capsys):
    assert (
        gate.main(
            ["--coverage", str(tmp_path / "absent.json"), "--root", str(tmp_path)]
        )
        == 1
    )
    assert "coverage JSON not found" in capsys.readouterr().out


def test_invalid_coverage_json_fails(gate, tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text("[1,2]", encoding="utf-8")
    assert gate.main(["--coverage", str(bad), "--root", str(tmp_path)]) == 1
    bad.write_text("{nope", encoding="utf-8")
    assert gate.main(["--coverage", str(bad), "--root", str(tmp_path)]) == 1
    assert "invalid coverage JSON" in capsys.readouterr().out


def test_fully_covered_changed_branch_passes(gate, repo, capsys):
    _, _, coverage = repo
    write_coverage(coverage, payload(API, [("one", 1, 3, [(0, 2, [1, 1])])]))
    assert run(gate, repo, "--shard", "share") == 0
    assert "2 branch arms in scope" in capsys.readouterr().out


def test_uncovered_changed_branch_fails(gate, repo, capsys):
    _, _, coverage = repo
    write_coverage(coverage, payload(API, [("one", 1, 3, [(0, 2, [1, 0])])]))
    assert run(gate, repo) == 1
    assert "one: missing branch 0 at line 2" in capsys.readouterr().out


def test_untouched_branch_in_changed_function_is_not_scoped(gate, repo, capsys):
    """Option (b): an edit on line 2 no longer drags line 3's old branch in."""
    _, _, coverage = repo
    write_coverage(
        coverage,
        payload(API, [("one", 1, 4, [(0, 2, [1, 1]), (1, 3, [1, 0])])]),
    )
    assert run(gate, repo) == 0
    assert "missing branch" not in capsys.readouterr().out


def test_untracked_file_is_judged_whole(gate, repo, monkeypatch, capsys):
    _, _, coverage = repo
    monkeypatch.setattr(gate, "changed_lines", lambda root, base: {})
    monkeypatch.setattr(gate, "untracked_files", lambda root: {API})
    write_coverage(coverage, payload(API, [("one", 1, 9, [(0, 7, [1, 0])])]))
    assert run(gate, repo) == 1
    assert "missing branch 0 at line 7" in capsys.readouterr().out


def test_other_shard_skips_the_file(gate, repo, capsys):
    _, _, coverage = repo
    write_coverage(coverage, payload(API, [("one", 1, 3, [(0, 2, [1, 0])])]))
    assert run(gate, repo, "--shard", "passcheck") == 0
    assert "0 branch arms in scope" in capsys.readouterr().out


def test_unowned_changed_file_fails(gate, repo, monkeypatch, capsys):
    rogue = repo[0] / "random" / "thing.ts"
    rogue.parent.mkdir()
    rogue.write_text("export const x = 1;\n", encoding="utf-8")
    write_coverage(repo[2], payload("random/thing.ts", []))
    monkeypatch.setattr(
        gate, "changed_lines", lambda root, base: {"random/thing.ts": set()}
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
    write_coverage(coverage, payload(API, [("one", 1, 4, [(0, 2, [1, 0])])]))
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
            API,
            [("one", 2, 4, [(0, 3, [1, 1])]), ("two", 1, 1, [(1, 1, [1, 0])])],
        ),
    )
    assert run(gate, repo, "--require-file", API, "--require-function", "one") == 0
    out = capsys.readouterr().out
    assert "2 branch arms in scope" in out
    assert "missing branch" not in out


def test_main_skips_non_frontend_and_non_required_entries(gate, repo, capsys):
    _, _, coverage = repo
    data = payload(API, [("one", 1, 3, [(0, 2, [1, 1])])])
    data.update(payload("notes.py", [("n", 1, 2, [])]))
    data.update(payload("share/src/__tests__/api.test.ts", [("t", 1, 2, [])]))
    data.update(payload("share/src/other.ts", [("o", 1, 2, [])]))
    write_coverage(coverage, data)
    assert run(gate, repo, "--require-file", API) == 0
    assert "2 branch arms in scope" in capsys.readouterr().out


def test_main_skips_unowned_unchanged_and_deleted_entries(gate, repo, monkeypatch):
    _, _, coverage = repo
    monkeypatch.setattr(
        gate,
        "changed_lines",
        lambda root, base: {API: {2}, "share/src/deleted.ts": {1}},
    )
    data = payload(API, [("one", 1, 3, [(0, 2, [1, 1])])])
    data.update(payload("random/other.ts", [("x", 1, 2, [(1, 1, [1, 0])])]))
    data.update(payload("share/src/unchanged.ts", [("y", 1, 2, [(2, 1, [1, 0])])]))
    data.update(payload("share/src/deleted.ts", [("z", 1, 2, [(3, 1, [1, 0])])]))
    write_coverage(coverage, data)
    assert run(gate, repo) == 0


# --- scoping rules against real git (#2729 option b) --------------------------

RULE = """export function checkLimit(nodes, limit) {
  const messages = [];
  if (nodes.length > limit) {
    messages.push('too many nodes in this flow: ' + limit);
  }
  if (!Array.isArray(nodes)) {
    messages.push('the flow has no list of nodes at all');
  }
  return messages.concat(collectWarningsForTheFlow(nodes));
}
"""
RULE_PATH = "share/src/rules.ts"
MOVED_PATH = "share/src/rules/limit.ts"


def rule_coverage(path, offset=0):
    """v8-shaped coverage of RULE starting at line 1 + offset.

    Branch 0 is the function itself, 1 the covered `limit` arm, 2 the old,
    never-tested defensive `isArray` arm.
    """
    o = offset
    return {
        path: {
            "fnMap": {"0": {"name": "checkLimit", "loc": span(1 + o, 10 + o)}},
            "branchMap": {
                "0": {"loc": span(1 + o, 10 + o), "locations": [span(1 + o, 10 + o)]},
                "1": {"loc": span(3 + o, 5 + o), "locations": [span(3 + o, 5 + o)]},
                "2": {"loc": span(6 + o, 8 + o), "locations": [span(6 + o, 8 + o)]},
            },
            "b": {"0": [4], "1": [1], "2": [0]},
        }
    }


def sh(repo, *args):
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=True
    )


@pytest.fixture()
def real(tmp_path):
    """A git repo whose base commit holds RULE in share/src/rules.ts."""
    root = tmp_path / "real"
    (root / "share" / "src").mkdir(parents=True)
    sh(root, "init", "-q")
    sh(root, "config", "user.email", "gate@example.com")
    sh(root, "config", "user.name", "Gate")
    sh(root, "config", "core.autocrlf", "false")
    (root / RULE_PATH).write_text(RULE, encoding="utf-8")
    sh(root, "add", "-A")
    sh(root, "commit", "-qm", "base")
    base = sh(root, "rev-parse", "HEAD").stdout.strip()
    return root, base


def commit(root, files, removed=()):
    for path, text in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    for path in removed:
        (root / path).unlink()
    sh(root, "add", "-A")
    sh(root, "commit", "-qm", "change")


def judge_real(gate, real, coverage_data, capsys):
    root, base = real
    coverage = root.parent / "coverage-final.json"
    coverage.write_text(json.dumps(coverage_data), encoding="utf-8")
    code = gate.main(["--coverage", str(coverage), "--base", base, "--root", str(root)])
    return code, capsys.readouterr().out


def test_call_site_edit_does_not_scope_the_old_defensive_branch(gate, real, capsys):
    root, _ = real
    commit(root, {RULE_PATH: RULE.replace("collectWarnings", "gatherWarnings")})
    code, out = judge_real(gate, real, rule_coverage(RULE_PATH), capsys)
    assert code == 0, out
    assert "1 branch arms in scope" in out  # only the function-level range


def test_edit_inside_the_untested_arm_is_scoped(gate, real, capsys):
    root, _ = real
    commit(root, {RULE_PATH: RULE.replace("no list of nodes", "no node list")})
    code, out = judge_real(gate, real, rule_coverage(RULE_PATH), capsys)
    assert code == 1
    assert "checkLimit: missing branch 2 at line 6" in out


def test_pure_move_into_a_new_module_counts_as_unchanged(gate, real, capsys):
    """FE1's shape: the rule moves (re-indented) and the old file re-exports."""
    root, _ = real
    moved = "".join(f"  {line}\n" for line in RULE.splitlines())
    commit(
        root,
        {
            MOVED_PATH: "export const rules = {\n" + moved + "};\n",
            RULE_PATH: "export { checkLimit } from './rules/limit';\n",
        },
    )
    data = rule_coverage(MOVED_PATH, offset=1)
    data.update({RULE_PATH: {"fnMap": {}, "branchMap": {}, "b": {}}})
    code, out = judge_real(gate, real, data, capsys)
    assert code == 0, out
    assert "missing branch" not in out


def test_move_plus_edit_scopes_the_edited_branch(gate, real, capsys):
    root, _ = real
    commit(
        root,
        {
            MOVED_PATH: RULE.replace("no list of nodes", "no node list"),
            RULE_PATH: "export { checkLimit } from './rules/limit';\n",
        },
    )
    code, out = judge_real(gate, real, rule_coverage(MOVED_PATH), capsys)
    assert code == 1
    assert "share/src/rules/limit.ts: checkLimit: missing branch 2 at line 6" in out


def test_copy_without_removal_is_new_code(gate, real, capsys):
    root, _ = real
    commit(root, {MOVED_PATH: RULE})
    code, out = judge_real(gate, real, rule_coverage(MOVED_PATH), capsys)
    assert code == 1
    assert "missing branch 2 at line 6" in out


def test_new_code_needs_full_branch_coverage(gate, real, capsys):
    root, _ = real
    extra = (
        "export function newRule(flow) {\n"
        "  return flow.nodes.length === 0 ? 'empty flow' : null;\n"
        "}\n"
    )
    commit(root, {RULE_PATH: RULE + extra})
    data = rule_coverage(RULE_PATH)
    file_cov = data[RULE_PATH]
    file_cov["fnMap"]["1"] = {"name": "newRule", "loc": span(11, 13)}
    file_cov["branchMap"]["3"] = {"loc": span(11, 13), "locations": [span(11, 13)]}
    file_cov["branchMap"]["4"] = {"loc": span(12, 12), "locations": [span(12, 12)]}
    file_cov["b"].update({"3": [1], "4": [0]})
    code, out = judge_real(gate, real, data, capsys)
    assert code == 1
    assert "newRule: missing branch 4 at line 12" in out
    assert "missing branch 2" not in out


def test_gate_runs_as_a_script(real):
    root, base = real
    coverage = root.parent / "coverage-final.json"
    coverage.write_text("{}", encoding="utf-8")
    completed = subprocess.run(
        [
            "python3" if os.name != "nt" else "python",
            os.path.abspath(SCRIPT),
            "--coverage",
            str(coverage),
            "--base",
            base,
            "--root",
            str(root),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "0 branch arms in scope" in completed.stdout
