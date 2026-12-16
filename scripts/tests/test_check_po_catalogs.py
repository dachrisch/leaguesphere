from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_po_catalogs.py"
spec = importlib.util.spec_from_file_location("check_po_catalogs", SCRIPT)
checker = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = checker
spec.loader.exec_module(checker)

HEADER = 'msgid ""\nmsgstr ""\n"Language: {language}\\n"\n\n'


def write_catalog(
    root: Path,
    locale: str,
    language: str,
    entries: str,
    *,
    header: str | None = None,
) -> Path:
    path = root / locale / language / "LC_MESSAGES/django.po"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = header if header is not None else HEADER.format(language=language)
    path.write_text(text + entries, encoding="utf-8")
    return path


def kinds(root: Path, allowlist: str = "") -> list[tuple[str, str, str]]:
    return [
        (finding.kind, finding.language, finding.msgid)
        for finding in checker.check(root, allowlist)
    ]


def test_fuzzy_entries_fail_except_the_header(tmp_path):
    write_catalog(
        tmp_path,
        "locale",
        "de",
        'msgid "Hallo"\nmsgstr "Hallo"\n',
        header='#, fuzzy\nmsgid ""\nmsgstr ""\n"Language: de\\n"\n\n',
    )
    write_catalog(tmp_path, "locale", "en", 'msgid "Hallo"\nmsgstr "Hello"\n')
    assert kinds(tmp_path) == []

    write_catalog(
        tmp_path,
        "locale",
        "de",
        '#, fuzzy\nmsgid "Neu"\nmsgstr "Neu"\n',
    )
    write_catalog(tmp_path, "locale", "en", 'msgid "Neu"\nmsgstr "New"\n')

    assert ("fuzzy", "de", "Neu") in kinds(tmp_path)


def test_empty_german_translation_fails(tmp_path):
    write_catalog(tmp_path, "locale", "de", 'msgid "Hallo"\nmsgstr ""\n')
    write_catalog(tmp_path, "locale", "en", 'msgid "Hallo"\nmsgstr "Hello"\n')

    assert kinds(tmp_path) == [("empty", "de", "Hallo")]


def test_empty_english_translation_passes_only_via_the_allowlist(tmp_path):
    write_catalog(tmp_path, "locale", "de", 'msgid "Hallo"\nmsgstr "Hallo"\n')
    write_catalog(tmp_path, "locale", "en", 'msgid "Hallo"\nmsgstr ""\n')

    assert kinds(tmp_path) == [("empty", "en", "Hallo")]

    allowlist = 'locale/en/LC_MESSAGES/django.po\ten\t"Hallo"\tlegacy gap\n'
    assert kinds(tmp_path, allowlist) == []

    with pytest.raises(ValueError, match="stale allowlist"):
        checker.check(
            tmp_path, 'locale/en/LC_MESSAGES/django.po\ten\t"Andere"\tlegacy gap\n'
        )


def test_missing_english_catalog_is_an_allowlistable_gap(tmp_path):
    write_catalog(tmp_path, "locale", "de", 'msgid "Hallo"\nmsgstr "Hallo"\n')

    assert kinds(tmp_path) == [("empty", "en", "Hallo")]


def test_dotted_keys_must_start_with_the_owning_app(tmp_path):
    entries = 'msgid "gamedays.form.title"\nmsgstr "Titel"\n'
    english = 'msgid "gamedays.form.title"\nmsgstr "Title"\n'
    write_catalog(tmp_path, "gamedays/locale", "de", entries)
    write_catalog(tmp_path, "gamedays/locale", "en", english)

    assert kinds(tmp_path) == []

    write_catalog(tmp_path, "officials/locale", "de", entries)
    write_catalog(tmp_path, "officials/locale", "en", english)

    assert kinds(tmp_path) == [
        ("ownership", "de", "gamedays.form.title"),
        ("ownership", "en", "gamedays.form.title"),
    ]


def test_root_catalog_is_owned_by_league_manager(tmp_path):
    write_catalog(
        tmp_path, "locale", "de", 'msgid "league_manager.menu.home"\nmsgstr "Start"\n'
    )
    write_catalog(
        tmp_path, "locale", "en", 'msgid "league_manager.menu.home"\nmsgstr "Home"\n'
    )
    assert kinds(tmp_path) == []

    write_catalog(
        tmp_path, "locale", "de", 'msgid "gamedays.menu.home"\nmsgstr "Start"\n'
    )
    write_catalog(
        tmp_path, "locale", "en", 'msgid "gamedays.menu.home"\nmsgstr "Home"\n'
    )

    assert ("ownership", "de", "gamedays.menu.home") in kinds(tmp_path)


def test_legacy_german_prose_is_accepted(tmp_path):
    prose = "Bitte einen Namen für die Saison angeben."
    write_catalog(tmp_path, "locale", "de", f'msgid "{prose}"\nmsgstr "{prose}"\n')
    write_catalog(
        tmp_path,
        "locale",
        "en",
        f'msgid "{prose}"\nmsgstr "Please provide a season name."\n',
    )

    assert kinds(tmp_path) == []


def test_obsolete_entries_are_ignored(tmp_path):
    write_catalog(
        tmp_path,
        "locale",
        "de",
        '#~ msgid "Alt"\n#~ msgstr ""\n',
    )
    write_catalog(tmp_path, "locale", "en", "")

    assert kinds(tmp_path) == []


def test_plural_forms_need_every_defined_translation(tmp_path):
    plural = (
        'msgid "Ein Team"\nmsgid_plural "Teams"\n'
        'msgstr[0] "Ein Team"\nmsgstr[1] "Teams"\n'
    )
    english = (
        'msgid "Ein Team"\nmsgid_plural "Teams"\n'
        'msgstr[0] "One team"\nmsgstr[1] "Teams"\n'
    )
    write_catalog(tmp_path, "locale", "de", plural)
    write_catalog(tmp_path, "locale", "en", english)
    assert kinds(tmp_path) == []

    write_catalog(
        tmp_path,
        "locale",
        "de",
        'msgid "Ein Team"\nmsgid_plural "Teams"\nmsgstr[0] "Ein Team"\n',
    )

    assert ("empty", "de", "Ein Team") in kinds(tmp_path)


def test_multiline_entries_are_concatenated(tmp_path):
    write_catalog(
        tmp_path,
        "locale",
        "de",
        'msgid "Hallo "\n"Welt"\nmsgstr "Hallo "\n"Welt"\n',
    )
    write_catalog(
        tmp_path,
        "locale",
        "en",
        'msgid "Hallo "\n"Welt"\nmsgstr "Hello "\n"world"\n',
    )

    assert kinds(tmp_path) == []


def test_entry_helpers():
    empty = checker.Entry(line=1)
    assert empty.msgstr == {}
    assert empty.key == ""
    assert empty.translation_missing()

    contextual = checker.Entry(line=1, msgctxt="ctx", msgid="id", msgstr={0: "x"})
    assert contextual.key == "ctx\x04id"
    assert not contextual.translation_missing()

    plural = checker.Entry(line=1, msgid="a", msgid_plural="b", msgstr={0: "x", 1: "y"})
    assert not plural.translation_missing()
    assert checker.Entry(
        line=1, msgid="a", msgid_plural="b", msgstr={0: "x"}
    ).translation_missing()
    assert checker.Entry(
        line=1, msgid="a", msgid_plural="b", msgstr={0: "x", 1: ""}
    ).translation_missing()


def test_parser_reads_context_plural_and_continuations(tmp_path):
    path = tmp_path / "django.po"
    path.write_text(
        'msgctxt "ct"\n"x"\nmsgid "Ein "\n"Team"\nmsgid_plural "Te"\n"ams"\n'
        'msgstr[0] "Ein "\n"Team"\nmsgstr[1] "Teams"\n\n'
        'msgid "Zweite"\nmsgstr "Zweite"\n',
        encoding="utf-8",
    )

    entries = checker.parse_po(path)

    assert entries[0].msgctxt == "ctx"
    assert entries[0].msgid == "Ein Team"
    assert entries[0].msgid_plural == "Teams"
    assert entries[0].msgstr == {0: "Ein Team", 1: "Teams"}
    assert entries[1].msgid == "Zweite"


def test_parser_finishes_an_entry_when_the_next_one_starts(tmp_path):
    path = tmp_path / "django.po"
    path.write_text(
        "# translator comment\n"
        'msgid "A"\nmsgstr "A"\nmsgid "B"\nmsgstr "B"\n'
        'msgctxt "c"\nmsgid "C"\nmsgstr "C"\n',
        encoding="utf-8",
    )

    assert [entry.msgid for entry in checker.parse_po(path)] == ["A", "B", "C"]
    assert checker.parse_po(path)[2].msgctxt == "c"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ('msgid_plural "x"\n', "msgid_plural without msgid"),
        ('msgstr "x"\n', "msgstr without msgid"),
        ('msgstr[0] "x"\n', "msgstr without msgid"),
        ('"orphan"\n', "continuation without field"),
        ("garbage\n", "unsupported line"),
        ('msgid "x\n', "bad quoted string"),
        ("msgid 42\n", "not a string"),
    ],
)
def test_parser_rejects_malformed_input(tmp_path, content, message):
    path = tmp_path / "bad.po"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        checker.parse_po(path)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("only-one-field\n", "must have path"),
        ("a\tde\tnot-json\treason\n", "invalid JSON"),
        ('a\tfr\t"x"\treason\n', "must describe a de/en msgid"),
        ('a\tde\t"x"\t\n', "must have path"),
        ('a\tde\t"x"\treason\na\tde\t"x"\treason\n', "duplicates"),
    ],
)
def test_allowlist_rejects_malformed_entries(content, message):
    with pytest.raises(ValueError, match=message):
        checker.parse_allowlist(content)


def test_main_passes_on_a_valid_tree(tmp_path, capsys):
    write_catalog(tmp_path, "locale", "de", 'msgid "Hallo"\nmsgstr "Hallo"\n')
    write_catalog(tmp_path, "locale", "en", 'msgid "Hallo"\nmsgstr "Hello"\n')
    allowlist = tmp_path / "allowlist.txt"
    allowlist.write_text("", encoding="utf-8")

    assert checker.main(["--root", str(tmp_path), "--allowlist", str(allowlist)]) == 0
    assert "passed" in capsys.readouterr().out


def test_main_rejects_a_missing_root(tmp_path, capsys):
    assert checker.main(["--root", str(tmp_path / "missing")]) == 2
    assert "not a directory" in capsys.readouterr().out


def test_main_prints_allowlist_candidates_and_then_fails(tmp_path, capsys):
    write_catalog(tmp_path, "locale", "de", 'msgid "Hallo"\nmsgstr ""\n')
    write_catalog(tmp_path, "locale", "en", 'msgid "Hallo"\nmsgstr "Hello"\n')
    allowlist = tmp_path / "allowlist.txt"
    allowlist.write_text("", encoding="utf-8")

    assert (
        checker.main(
            [
                "--root",
                str(tmp_path),
                "--allowlist",
                str(allowlist),
                "--update-allowlist",
            ]
        )
        == 0
    )
    assert '"Hallo"' in capsys.readouterr().out

    assert checker.main(["--root", str(tmp_path), "--allowlist", str(allowlist)]) == 1
    assert "FAILED" in capsys.readouterr().out


def test_main_update_allowlist_without_findings(tmp_path, capsys):
    write_catalog(tmp_path, "locale", "de", 'msgid "Hallo"\nmsgstr "Hallo"\n')
    write_catalog(tmp_path, "locale", "en", 'msgid "Hallo"\nmsgstr "Hello"\n')
    allowlist = tmp_path / "allowlist.txt"
    allowlist.write_text("", encoding="utf-8")

    assert (
        checker.main(
            [
                "--root",
                str(tmp_path),
                "--allowlist",
                str(allowlist),
                "--update-allowlist",
            ]
        )
        == 0
    )
    assert "No new findings." in capsys.readouterr().out


def test_main_update_allowlist_prints_a_shared_key_once(tmp_path, capsys):
    write_catalog(tmp_path, "locale", "de", '#, fuzzy\nmsgid "Neu"\nmsgstr ""\n')
    write_catalog(tmp_path, "locale", "en", 'msgid "Neu"\nmsgstr "New"\n')
    allowlist = tmp_path / "allowlist.txt"
    allowlist.write_text("", encoding="utf-8")

    assert (
        checker.main(
            [
                "--root",
                str(tmp_path),
                "--allowlist",
                str(allowlist),
                "--update-allowlist",
            ]
        )
        == 0
    )
    assert capsys.readouterr().out.count('"Neu"') == 1


def test_main_reports_a_stale_allowlist(tmp_path, capsys):
    allowlist = tmp_path / "allowlist.txt"
    allowlist.write_text(
        'locale/en/LC_MESSAGES/django.po\ten\t"Alt"\tlegacy\n', encoding="utf-8"
    )
    write_catalog(tmp_path, "locale", "de", 'msgid "Hallo"\nmsgstr "Hallo"\n')
    write_catalog(tmp_path, "locale", "en", 'msgid "Hallo"\nmsgstr "Hello"\n')

    assert checker.main(["--root", str(tmp_path), "--allowlist", str(allowlist)]) == 2
    assert "stale allowlist" in capsys.readouterr().out


def test_main_reports_an_unreadable_allowlist_and_a_missing_one(tmp_path, capsys):
    allowlist = tmp_path / "allowlist"
    allowlist.mkdir()

    assert checker.main(["--root", str(tmp_path), "--allowlist", str(allowlist)]) == 2
    assert "cannot read allowlist" in capsys.readouterr().out

    assert (
        checker.main(
            ["--root", str(tmp_path), "--allowlist", str(tmp_path / "missing.txt")]
        )
        == 0
    )


def test_main_reports_a_parse_error(tmp_path, capsys):
    write_catalog(tmp_path, "locale", "de", "garbage\n")

    assert checker.main(["--root", str(tmp_path)]) == 2
    assert "unsupported line" in capsys.readouterr().out


def test_key_prefix_ownership_applies_to_placeholder_and_plural_keys(tmp_path):
    own = (
        'msgid "gamedays.detail.team_saved %(name)s"\n'
        'msgstr "Team %(name)s gespeichert"\n\n'
        'msgid "gamedays.detail.count %(count)s"\n'
        'msgid_plural "gamedays.detail.count_plural %(count)s"\n'
        'msgstr[0] "%(count)s Team"\nmsgstr[1] "%(count)s Teams"\n'
    )
    foreign = 'msgid "gamedays.detail.team_saved %(name)s"\nmsgstr "Team gespeichert"\n'
    write_catalog(tmp_path, "gamedays/locale", "de", own)
    write_catalog(tmp_path, "gamedays/locale", "en", own)
    write_catalog(tmp_path, "officials/locale", "de", foreign)
    write_catalog(tmp_path, "officials/locale", "en", foreign)

    assert kinds(tmp_path) == [
        ("ownership", "de", "gamedays.detail.team_saved %(name)s"),
        ("ownership", "en", "gamedays.detail.team_saved %(name)s"),
    ]


def test_own_prefixed_placeholder_key_passes(tmp_path):
    entries = 'msgid "gamedays.detail.team_saved %(name)s"\nmsgstr "Gespeichert"\n'
    write_catalog(tmp_path, "gamedays/locale", "de", entries)
    write_catalog(tmp_path, "gamedays/locale", "en", entries)

    assert kinds(tmp_path) == []


def test_prose_msgids_with_dots_are_not_ownership_checked(tmp_path):
    prose = (
        'msgid "z.B. gespeichert"\nmsgstr "z.B. gespeichert"\n\n'
        'msgid "Team 1. Liga"\nmsgstr "Team 1. Liga"\n'
    )
    write_catalog(tmp_path, "locale", "de", prose)
    write_catalog(tmp_path, "locale", "en", prose)

    assert kinds(tmp_path) == []
