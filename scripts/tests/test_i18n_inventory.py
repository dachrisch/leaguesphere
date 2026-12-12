from __future__ import annotations

from pathlib import Path

from scripts.i18n_inventory import scan_file, scan_repository


def write(root: Path, relative: str, content: str = "placeholder") -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def values_for(path: str, source: str) -> list[str]:
    return [value for _area, value in scan_file(Path(path), source)]


def test_python_user_facing_literals_are_counted():
    source = """
messages.success(request, "Gespeichert")
raise ValidationError("Fehler")
Field(label="Name", help_text="Hilfe")
"""

    assert values_for("accounts/forms.py", source) == [
        "Gespeichert",
        "Fehler",
        "Name",
        "Hilfe",
    ]


def test_template_text_attributes_and_scripts_and_translated_blocks():
    source = """
<p>Unverpackter Text</p>
<button title="Titel" aria-label="Beschriftung">Klick mich</button>
<script>const text = "Skripttext";</script>
{% translate "Übersetzt" %}
{% blocktranslate %}Ebenfalls übersetzt{% endblocktranslate %}
"""

    assert values_for("accounts/templates/page.html", source) == [
        "Unverpackter Text",
        "Titel",
        "Beschriftung",
        "Klick mich",
        "Skripttext",
    ]


def test_tsx_jsx_text_and_placeholder_are_counted():
    source = """
export function Example() {
  return <button placeholder="Suchen">Jetzt los</button>;
}
"""

    assert values_for("scorecard_v2/src/Example.tsx", source) == [
        "Suchen",
        "Jetzt los",
    ]


def test_repository_excludes_generated_vendor_and_test_paths(tmp_path: Path):
    included = "<p>Zu zählen</p>"
    excluded_paths = [
        "node_modules/vendor/page.html",
        ".venv/lib/page.html",
        ".install/generated/page.html",
        "app/coverage/page.html",
        "htmlcov/page.html",
        "app/static/page.html",
        "app/migrations/0001_initial.py",
        "app/__tests__/page.tsx",
        "app/src/Example.test.tsx",
        "app/src/i18n/locales/de.ts",
    ]
    write(tmp_path, "app/templates/page.html", included)
    for relative in excluded_paths:
        write(tmp_path, relative, included)

    result = scan_repository(tmp_path)

    assert (
        sum(item["count"] for group in result.values() for item in group.values()) == 1
    )
