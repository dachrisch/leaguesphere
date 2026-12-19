from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys

SCRIPT = Path(__file__).resolve().parents[1] / "check_i18n_frontend.py"
spec = importlib.util.spec_from_file_location("check_i18n_frontend", SCRIPT)
checker = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = checker
spec.loader.exec_module(checker)


def write_catalog(app: Path, language: str, namespace: str, data: dict) -> None:
    path = app / "src/i18n/locales" / language / f"{namespace}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def test_flatten_keys_reads_nested_leaves_and_plural_forms():
    assert checker.flatten_keys({"a": {"b": "x", "c": {"d": "y"}}, "e_one": "z"}) == [
        "a.b",
        "a.c.d",
        "e_one",
    ]


def test_compare_catalogs_names_both_directions():
    missing_in_target, missing_in_source = checker.compare_catalogs(
        {"a": "1", "b": {"c": "2"}}, {"a": "1", "d": "3"}
    )

    assert missing_in_target == ["b.c"]
    assert missing_in_source == ["d"]


def test_matching_catalogs_pass(tmp_path):
    app = tmp_path / "demo"
    write_catalog(app, "de", "ui", {"hello": "Hallo"})
    write_catalog(app, "en", "ui", {"hello": "Hello"})

    assert checker.check_app(app) == []


def test_missing_and_extra_keys_are_reported(tmp_path):
    app = tmp_path / "demo"
    write_catalog(app, "de", "ui", {"hello": "Hallo", "onlyDe": "Nur"})
    write_catalog(app, "en", "ui", {"hello": "Hello", "onlyEn": "Only"})

    assert checker.check_app(app) == [
        "demo/ui: missing in en: onlyDe",
        "demo/ui: missing in de: onlyEn",
    ]


def test_namespace_only_on_one_side_is_reported(tmp_path):
    app = tmp_path / "demo"
    write_catalog(app, "de", "ui", {"a": "A"})
    write_catalog(app, "en", "error", {"a": "A"})

    problems = checker.check_app(app)

    assert "demo/error: missing in de: a" in problems
    assert "demo/ui: missing in en: a" in problems


def test_discover_apps_skips_an_app_without_catalogs(tmp_path):
    (tmp_path / "with").mkdir()
    write_catalog(tmp_path / "with", "de", "ui", {"a": "A"})
    (tmp_path / "without").mkdir()

    assert [app.name for app in checker.discover_apps(tmp_path)] == ["with"]


def test_main_fails_on_a_mismatch(tmp_path, capsys):
    app = tmp_path / "demo"
    write_catalog(app, "de", "ui", {"a": "A"})
    write_catalog(app, "en", "ui", {})

    assert checker.main(["--root", str(tmp_path)]) == 1
    assert "missing in en: a" in capsys.readouterr().out


def test_main_passes_with_matching_catalogs(tmp_path, capsys):
    app = tmp_path / "demo"
    write_catalog(app, "de", "ui", {"a": "A"})
    write_catalog(app, "en", "ui", {"a": "A"})

    assert checker.main(["--root", str(tmp_path)]) == 0
    assert "parity OK" in capsys.readouterr().out


def test_an_explicit_app_without_catalogs_is_skipped(tmp_path, capsys):
    (tmp_path / "empty").mkdir()

    assert checker.main(["--root", str(tmp_path), "empty"]) == 0
    assert "skipped" in capsys.readouterr().out
