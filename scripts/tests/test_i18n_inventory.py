from __future__ import annotations

import json
import os
from collections import Counter
from pathlib import Path

import pytest

import scripts.i18n_inventory as inventory
from scripts.i18n_inventory import scan_file, scan_repository


def write(root: Path, relative: str, content: str = "placeholder") -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def values_for(path: str, source: str) -> list[str]:
    return [value for _area, value in scan_file(Path(path), source)]


def test_python_user_facing_literals_and_class_assignments_are_counted():
    source = """
messages.success(request, "Gespeichert")
messages.error(request, "react")
raise ValidationError({"field": ["Fehler"]})
Field(label="Name", help_text="Hilfe", error_messages={"required": "Pflicht"}, verbose_name="Feld")
add_error(request, "field", "Fehler hinzugefügt")
HttpResponse("Antwort")
JsonResponse({"status": "JSON Antwort"})
class Meta:
    verbose_name = "Eintrag"
    verbose_name_plural = "Einträge"
    choices = [("code", "Auswahl")]
"""
    values = values_for("accounts/forms.py", source)

    assert Counter(values) == Counter(
        [
            "Gespeichert",
            "react",
            "Fehler",
            "Name",
            "Hilfe",
            "Pflicht",
            "Feld",
            "Fehler hinzugefügt",
            "Antwort",
            "JSON Antwort",
            "Eintrag",
            "Einträge",
            "Auswahl",
        ]
    )
    assert "required" not in values
    assert "field" not in values
    assert "code" not in values


def test_python_invalid_source_is_ignored():
    assert values_for("accounts/forms.py", "messages.success(\n") == []


def test_template_text_attributes_and_scripts_and_translated_blocks():
    source = """
<p>Unverpackter Text</p>
<button title="{{ title }} Save" aria-label="Beschriftung" value="Buttonwert">Klick mich</button>
<img alt="Alternativtext" />
<input placeholder="Suchen" value="Eingabewert" />
<input type="hidden" value="Geheim" />
<script>const text = "Skripttext";</script>
<style>.class { content: "Nicht zählen"; }</style>
{% translate "Übersetzt" %}
{% translate %}Block übersetzt{% endtranslate %}
{% blocktranslate %}Ebenfalls übersetzt{% endblocktranslate %}
"""
    assert values_for("accounts/templates/page.html", source) == [
        "Unverpackter Text",
        "Save",
        "Beschriftung",
        "Buttonwert",
        "Klick mich",
        "Alternativtext",
        "Suchen",
        "Eingabewert",
        "Skripttext",
    ]


def test_template_self_closing_and_parser_error(monkeypatch):
    assert values_for(
        "page.html", '<img alt="Bild" /><input placeholder="Name" />'
    ) == [
        "Bild",
        "Name",
    ]

    def fail_feed(_self, _source):
        raise AssertionError("malformed parser input")

    monkeypatch.setattr(inventory._TemplateParser, "feed", fail_feed)
    assert values_for("page.html", "<p>ignored</p>") == []


def test_tsx_jsx_text_with_expression_and_placeholder_are_counted():
    source = """
export function Example() {
  return <button placeholder="Suchen">Jetzt {name}, weiter</button>;
}
"""
    assert values_for("scorecard_v2/src/Example.tsx", source) == [
        "Suchen",
        "Jetzt, weiter",
    ]


def test_frontend_drops_code_fragments():
    source = """
import React from "react";
import type { FlowchartNode } from "../types/flowchart";
const packageName = "ls-client";
const classes = "btn-primary sm danger";
const typeName = "FlowchartNode";
const primitive = "string";
const codeWords = [
  "button", "home", "away", "text", "sm", "danger", "number", "true",
  "winner", "loser", "group", "bi", "CONSTANT_CASE", "snake_case",
  "onClose", "myComponent", "btn-primary", "../types/flowchart", "ls-client",
  "http://example.invalid", "types.js", "types.json", "theme.css", "page.html", "A",
];
const id = "myComponent";
const otherId = "sheetnote";
const residue = ")} : - 0";
const url = "https://example.invalid";
const file = "types.ts";
const staticCode = `react ${name}`;
const markup = <div>-<span>0</span><span>)}</span><span>:</span><span>offen</span></div>;
const ok = "OK";
const start = "Start";
const team = "Team";
const touchdown = "Touchdown";
const save = "Speichern";
const yes = "Ja";
const all = "Alle Spiele anzeigen";
const lowerPhrase = "alle spiele anzeigen";
const slashPhrase = "Raumgewinn / Verlust";
const slashTitle = "Summe aller Spiele (DFFL Spiele / Spiele außerhalb der DFFL)";
const urlTitle = "Read https://example.invalid/help for details";
const point = "1-Extra-Punkt";
const german = "grüße";
const standaloneA = "A";
const standaloneB = "B";
"""
    assert values_for("app/src/Example.tsx", source) == [
        "OK",
        "Start",
        "Team",
        "Touchdown",
        "Speichern",
        "Ja",
        "Alle Spiele anzeigen",
        "alle spiele anzeigen",
        "Raumgewinn / Verlust",
        "Summe aller Spiele (DFFL Spiele / Spiele außerhalb der DFFL)",
        "Read https://example.invalid/help for details",
        "1-Extra-Punkt",
        "grüße",
        "offen",
    ]
    assert values_for(
        "app/templates/page.html",
        "<p>-</p><p>0</p><p>/</p><p>:</p><p>Klick mich</p><p>unbekannt</p>",
    ) == ["Klick mich", "unbekannt"]


def test_frontend_counts_template_literal_static_segments_and_ignores_comments():
    source = """
const message = `Hallo ${name}, willkommen`;
const another = `Nur Text`;
const url = "https://example.invalid/a"; // ignored comment
"""
    assert values_for("app/src/example.ts", source) == [
        "Hallo",
        ", willkommen",
        "Nur Text",
    ]


def test_repository_exclusions_and_static_source_boundaries(tmp_path: Path):
    included = "<p>Zu zählen</p>"
    ignored = [
        "node_modules/vendor/page.html",
        ".venv/lib/page.html",
        ".install/generated/page.html",
        ".git/objects/example.ts",
        ".worktrees/other/app.html",
        ".secret/page.html",
        "app/.hidden.ts",
        "venv/lib/page.html",
        "dist/page.html",
        "app/coverage/page.html",
        "htmlcov/page.html",
        "app/migrations/0001_initial.py",
        "app/__tests__/page.tsx",
        "app/src/Example.test.tsx",
        "app/src/i18n/locales/de.ts",
        "app/src/generated/api.d.ts",
        "scripts/equivalence/public_golden/page.html",
        "app/tests/test_example.py",
        "app/service/test_example.py",
        "app/service/example_test.py",
        "app/static/app/js/bundle.js",
        "scorecard/static/scorecard/js/main.js",
        "tests/load/example.js",
        "hardening/example.js",
    ]
    included_static = [
        "league_manager/static/league_manager/js/live_nav.js",
        "officials/static/officials/js/statistics_toggle.js",
        "officials/static/officials/js/all_teams_search.js",
        "scorecard_v2/static/scorecard_v2/sw.js",
        "scorecard_v2/static/scorecard_v2/offline.html",
        "scorecard_v2/static/scorecard_v2/app-shell.html",
    ]
    write(tmp_path, "app/templates/page.html", included)
    (tmp_path / "app" / "templates" / "broken.html").write_bytes(
        b"\xff\xfe<p>kaputt</p>"
    )
    for relative in ignored:
        write(tmp_path, relative, included)
    for relative in included_static:
        write(tmp_path, relative, 'messages.success(request, "Static text")')

    result = scan_repository(tmp_path)
    found_files = {
        file["path"]
        for areas in result.values()
        for data in areas.values()
        for file in data["files"]
    }
    assert found_files == {"app/templates/page.html", *included_static}


def test_repository_skips_symlinks_and_uses_utf8_sig_and_latin1(tmp_path: Path):
    write(tmp_path, "app/utf8.py", '\ufeffmessages.success(request, "Grüße")')
    latin = tmp_path / "app" / "latin.py"
    latin.write_bytes('messages.success(request, "Grüße")'.encode("latin-1"))
    target = write(tmp_path, "app/target.py", 'messages.success(request, "Target")')
    link = tmp_path / "app" / "linked.py"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlinks are not supported")

    result = scan_repository(tmp_path)
    values = [
        name
        for areas in result.values()
        for data in areas.values()
        for file in data["files"]
        for name in [file["path"]]
    ]
    assert set(values) == {"app/utf8.py", "app/latin.py", "app/target.py"}


def test_scan_file_ignores_unknown_suffix():
    assert values_for("readme.txt", 'messages.success(request, "ignored")') == []


def test_cli_markdown_and_json_stdout_app_match_and_mismatch(tmp_path, capsys):
    write(tmp_path, "scorecard_v2/src/ui.tsx", "<button>Go</button>")

    assert inventory.main(["--root", str(tmp_path), "--app", "scorecard_v2"]) == 0
    markdown = capsys.readouterr().out
    assert "# i18n String Inventory" in markdown
    assert "scorecard_v2" in markdown

    assert (
        inventory.main(
            ["--root", str(tmp_path), "--app", "missing", "--format", "json"]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out) == {}

    assert inventory.main(["--root", str(tmp_path), "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["scorecard_v2"]["frontend"]["count"] == 1


def test_cli_output_creates_parent_directories(tmp_path):
    write(tmp_path, "app/page.html", "<p>Visible</p>")
    output = tmp_path / "nested" / "output" / "inventory.md"

    assert inventory.main(["--root", str(tmp_path), "--output", str(output)]) == 0
    assert "Visible" not in output.read_text(encoding="utf-8")
    assert "Total candidate strings: 1" in output.read_text(encoding="utf-8")


def test_cli_rejects_non_directory_and_invalid_format(tmp_path):
    with pytest.raises(SystemExit) as missing_root:
        inventory.main(["--root", str(tmp_path / "missing")])
    assert missing_root.value.code == 2

    with pytest.raises(SystemExit) as invalid_format:
        inventory.main(["--format", "yaml"])
    assert invalid_format.value.code == 2


def test_python_edge_cases():
    source = """
messages.success(request, "   ")
HttpResponse(content="Mit Schlüsselwort")
Field(choices="keine Liste", max_length=10)
Field(choices=[("einzeln",), ("code", "Auswahl")])
(lambda: 0)()
"""
    values = values_for("app/forms.py", source)

    assert "Mit Schlüsselwort" in values
    assert "Auswahl" in values
    assert "einzeln" not in values


def test_frontend_lexer_edge_cases():
    assert values_for("app/src/a.ts", 'const s = "a\\"b"; // tail') == []
    assert values_for("app/src/b.ts", '/* block */ const a = "x";') == []
    assert values_for("app/src/c.ts", "/* unterminated") == []
    assert values_for("app/src/d.ts", 'const s = "unterminated') == []
    assert values_for("app/src/e.tsx", "<div>{value}</div>") == []

    source = (
        "const a = `${name}`; "
        'const b = `Hallo ${fn("a\\"b", \'c\')} ${ {d: 1}.d } Ende`;'
    )
    values = values_for("app/src/f.ts", source)
    assert "Hallo" in values
    assert "Ende" in values


def test_generated_bundle_boundaries():
    assert inventory._is_generated_bundle(Path("app/static/app/vendor/lib.js")) is False
    assert (
        inventory._is_generated_bundle(
            Path("journey/static/journey_dashboard/index.html")
        )
        is True
    )
    assert (
        inventory._is_generated_bundle(
            Path("journey/static/journey_dashboard/notes.txt")
        )
        is False
    )
    assert inventory._is_generated_bundle(Path("share/static/share/widget.js")) is True
    assert (
        inventory._is_generated_bundle(
            Path("scorecard_v2/static/scorecard_v2/app-shell.html")
        )
        is False
    )


def test_module_entry_point(tmp_path, monkeypatch):
    import runpy
    import sys

    write(tmp_path, "app/page.html", "<p>Hallo</p>")
    script = Path(__file__).resolve().parents[2] / "scripts" / "i18n_inventory.py"
    monkeypatch.setattr(sys, "argv", [str(script), "--root", str(tmp_path)])

    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(str(script), run_name="__main__")

    assert exit_info.value.code == 0
