"""Tests for scripts/check_event_literals.py (N5 gate G8)."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_event_literals.py"

SPORT = {
    "events": [
        {"code": "touchdown", "wire": "Touchdown", "label": "Touchdown"},
        {"code": "penalty", "wire": "Strafe", "label": "Strafe"},
        {"code": "pat1", "wire": "1-Extra-Punkt", "label": "PAT 1"},
    ]
}


@pytest.fixture()
def gate():
    spec = importlib.util.spec_from_file_location("check_event_literals", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(root, path, text):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def sh(root, *args):
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


@pytest.fixture()
def repo(tmp_path):
    sh(tmp_path, "init", "-q", "-b", "main")
    sh(tmp_path, "config", "user.email", "gate@example.invalid")
    sh(tmp_path, "config", "user.name", "gate")
    sh(tmp_path, "config", "core.autocrlf", "false")
    write(tmp_path, "gameevents/sport/flag.json", json.dumps(SPORT))
    write(tmp_path, "app/src/old.ts", "export const OLD = WIRE.touchdown;\n")
    sh(tmp_path, "add", "-A")
    sh(tmp_path, "commit", "-q", "-m", "base")
    return tmp_path


def test_vocabulary_maps_wires_and_labels_to_codes(gate, repo):
    vocabulary = gate.load_vocabulary(repo)

    assert vocabulary == {
        "Touchdown": "touchdown",
        "Strafe": "penalty",
        "1-Extra-Punkt": "pat1",
        "PAT 1": "pat1",
    }


def test_a_definition_without_events_adds_nothing(gate, tmp_path):
    write(tmp_path, "gameevents/sport/empty.json", "{}")

    assert gate.load_vocabulary(tmp_path) == {}


@pytest.mark.parametrize(
    ("path", "checked"),
    [
        ("scorecard_v2/src/app/drive.ts", True),
        ("gamedays/service/gamelog.py", True),
        ("scorecard/src/Details.jsx", True),
        ("scorecard_v2/README.md", False),
        ("gameevents/sport/flag_football_5v5.json", False),
        ("gameevents/service/vocabulary.py", False),
        ("packages/ls-client/src/vocabulary.ts", False),
        ("packages/ls-client/src/vocabulary.contract.ts", False),
        ("scripts/equivalence/scenarios.py", False),
        ("gamedays/tests/test_gamelog.py", False),
        ("scorecard_v2/src/__tests__/vocabulary/fixtures.ts", False),
        ("gamedays/migrations/0001_initial.py", False),
        # Hand-written static scripts are judged; built bundles are git-ignored.
        ("league_manager/static/league_manager/js/live_nav.js", True),
        ("gamedays/static/gamedays/js/jquery.bracket.min.js", False),
        ("passcheck/vite.config.mts", True),
        ("app/src/config.cts", True),
        ("gamedays/templates/gamedays/game_detail.html", True),
        ("docs/index.html", False),
        ("liveticker/tests.py", False),
        ("scripts/stage/e2e-game-test.js", False),
        ("load-test-k6.js", False),
        ("scorecard/src/setupTests.js", False),
        ("scorecard_v2/vitest.config.ts", False),
        ("gamedays/service/contest.py", True),
        ("officials/service/attestation.py", True),
        ("gamedays/service/test_helpers.py", False),
        ("gamedays/service/gamelog_test.py", False),
        ("gamedays/conftest.py", False),
        ("scorecard_v2/src/app/drive.test.ts", False),
        ("share/src/lib/types.spec.ts", False),
    ],
)
def test_is_checked(gate, path, checked):
    assert gate.is_checked(path) is checked


def test_python_literals_skip_comments_bytes_and_fstrings(gate):
    text = "\n".join(
        [
            "# 'Touchdown' in a comment",
            "A = 'Touchdown'",
            'B = b"Strafe"',
            'C = f"{A} Strafe"',
            'D = """Strafe"""',
        ]
    )

    assert gate.python_literals(text) == [(2, "Touchdown"), (5, "Strafe")]


def test_python_literals_read_fstrings_without_placeholders(gate):
    text = "\n".join(
        [
            'A = f"Touchdown"',
            'B = f"{A}"',
            'C = f""',
            "D = f'{\"Strafe\"}'",
        ]
    )

    assert gate.python_literals(text) == [(1, "Touchdown"), (4, "Strafe")]


def test_python_literals_of_broken_source_are_empty(gate, capsys):
    assert gate.python_literals("A = '''never closed", "a.py") == []
    assert "a.py does not tokenize" in capsys.readouterr().err


def test_js_literals_skip_comments_and_regexes(gate):
    text = "\n".join(
        [
            "// 'Touchdown' in a comment",
            '/* "Strafe"',
            "   still a comment */",
            "const a = 'Touchdown';",
            'const b = "Str\\"afe";',
            "const r = /'Strafe'[/]/.test(x);",
            "const d = width / 2 / 'Strafe'.length;",
        ]
    )

    assert gate.js_literals(text) == [
        (4, "Touchdown"),
        (5, 'Str\\"afe'),
        (7, "Strafe"),
    ]


def test_js_literals_read_plain_templates_only(gate):
    text = "\n".join(
        [
            "const a = `Strafe`;",
            "const b = `${team} Strafe`;",
            "const c = `multi",
            "line ${`Touchdown`}`;",
            "const d = `esc\\`aped`;",
            "const e = 'Touchdown';",
        ]
    )

    assert gate.js_literals(text) == [
        (1, "Strafe"),
        (5, "esc\`aped"),
        (6, "Touchdown"),
    ]


def test_js_literals_read_a_regex_after_a_keyword(gate):
    text = "\n".join(
        [
            "function f(x) { return /'Strafe'/.test(x); }",
            "const a = 'Touchdown';",
            "const b = typeof /x'/;",
            "const c = total / count / 'Strafe'.length;",
        ]
    )

    assert gate.js_literals(text) == [(2, "Touchdown"), (4, "Strafe")]


def test_template_literals_read_quoted_strings_outside_comments(gate):
    text = "\n".join(
        [
            '{% if row.event == "Strafe" %}',
            "<option value='Touchdown'>Touchdown</option>",
            '<!-- "Strafe" in an HTML comment -->',
            '{# "Strafe" in a template comment #}',
            '{% comment %}"Strafe"',
            '"Touchdown"{% endcomment %}',
            "<p>geht's los</p>",
            '<span title="PAT 1">',
        ]
    )

    assert gate.template_literals(text) == [
        (1, "Strafe"),
        (2, "Touchdown"),
        (8, "PAT 1"),
    ]


def test_unclosed_template_comments_end_the_scan(gate):
    assert gate.template_literals("'Strafe' <!-- 'Touchdown'") == [(1, "Strafe")]


def test_unterminated_templates_and_regexes_end_the_scan(gate):
    assert gate.js_literals("const r = /a\\/b/;\nconst t = `open") == [(2, "open")]
    assert gate.js_literals("const r = /open") == []


def test_comments_running_to_the_end_of_the_file(gate):
    assert gate.js_literals("const a = 'Strafe'; // 'Touchdown'") == [(1, "Strafe")]
    assert gate.js_literals("const a = 'Strafe'; /* 'Touchdown'") == [(1, "Strafe")]


def test_an_unclosed_quote_ends_at_the_line(gate):
    text = "<p>geht's los</p>\nconst a = 'Strafe';"

    assert gate.js_literals(text) == [(2, "Strafe")]


def test_findings_on_every_line_without_pragma(gate):
    text = "\n".join(
        [
            "const a = 'Touchdown';",
            "const b = 'Strafe';",
            "const c = 'Spiel beendet'; // event-literal: allow -- not an event",
            "const d = 'Strafe'; // event-literal: allow --",
            "const e = 'PAT 1';",
            "const f = 'Serie';",
        ]
    )
    vocabulary = {
        "Touchdown": "touchdown",
        "Strafe": "penalty",
        "Spiel beendet": "period_end",
        "PAT 1": "pat1",
    }

    findings = gate.findings_for("x.ts", text, vocabulary)

    assert findings == [
        ("x.ts", 1, "Touchdown", "touchdown"),
        ("x.ts", 2, "Strafe", "penalty"),
        ("x.ts", 4, "Strafe", "penalty"),
        ("x.ts", 5, "PAT 1", "pat1"),
    ]


def test_check_passes_without_literals(gate, repo, capsys):
    write(repo, "app/src/new.ts", "export const NAME = WIRE.touchdown;\n")
    write(repo, "app/src/new.test.ts", "expect(x).toBe('Touchdown');\n")
    write(repo, "README.md", "'Touchdown'\n")
    sh(repo, "add", "-A")

    assert gate.check(repo) == 0
    assert "check_event_literals OK: no event-name literal in 5 files" in (
        capsys.readouterr().out
    )


def test_check_fails_on_a_new_literal(gate, repo, capsys):
    write(repo, "app/src/new.ts", "\nexport const NAME = 'Strafe';\n")
    write(repo, "app/views.py", "EVENT = '1-Extra-Punkt'\n")
    sh(repo, "add", "-A")
    sh(repo, "commit", "-q", "-m", "literals")

    assert gate.check(repo) == 1
    err = capsys.readouterr().err
    assert "app/src/new.ts:2: 'Strafe' is the event 'penalty'" in err
    assert "app/views.py:1: '1-Extra-Punkt' is the event 'pat1'" in err
    assert "2 event-name literal(s)" in err


def test_check_judges_the_whole_tree_not_the_diff(gate, repo, capsys):
    # A literal that was already on the base branch still fails.
    write(repo, "app/src/old.ts", 'export const OLD = "Touchdown";\n')
    sh(repo, "commit", "-q", "-am", "old literal")

    assert gate.check(repo) == 1
    assert "app/src/old.ts:1: 'Touchdown'" in capsys.readouterr().err


def test_check_judges_django_templates(gate, repo, capsys):
    write(repo, "app/templates/app/row.html", '{% if e == "Strafe" %}x{% endif %}\n')
    write(repo, "app/tests.py", "assert row.event == 'Strafe'\n")

    assert gate.check(repo) == 1
    err = capsys.readouterr().err
    assert "app/templates/app/row.html:1: 'Strafe' is the event 'penalty'" in err
    assert "app/tests.py" not in err


def test_check_reads_untracked_files_but_not_ignored_ones(gate, repo, capsys):
    write(repo, ".gitignore", "generated/\n")
    write(repo, "generated/out.ts", "export const X = 'Strafe';\n")
    write(repo, "app/src/untracked.ts", "export const NEW = 'Strafe';\n")

    assert gate.check(repo) == 1
    err = capsys.readouterr().err
    assert "app/src/untracked.ts:1:" in err
    assert "generated/out.ts" not in err


def test_check_skips_a_tracked_file_deleted_in_the_tree(gate, repo):
    (repo / "app/src/old.ts").unlink()

    assert gate.check(repo) == 0


def test_check_fails_without_a_vocabulary(gate, tmp_path, capsys):
    assert gate.check(tmp_path) == 1
    assert "no events" in capsys.readouterr().err


def test_check_fails_when_git_ls_files_fails(gate, tmp_path, capsys):
    write(tmp_path, "gameevents/sport/flag.json", json.dumps(SPORT))
    (tmp_path / ".git").write_text("not a repository", encoding="utf-8")

    assert gate.check(tmp_path) == 1
    assert "git ls-files failed" in capsys.readouterr().err


def test_main_parses_arguments(gate, repo):
    assert gate.main(["--root", str(repo)]) == 0
