from __future__ import annotations

import importlib.util
import os
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_i18n_backend.py"
spec = importlib.util.spec_from_file_location("check_i18n_backend", SCRIPT)
checker = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = checker
spec.loader.exec_module(checker)


def write(root: Path, relative: str, content: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_clean_file_passes_when_all_candidates_are_allowlisted(tmp_path):
    write(tmp_path, "example/views.py", 'messages.success(request, "Gespeichert")\n')
    entry = 'example/views.py\tpython\t"Gespeichert"\tlegacy baseline\n'

    assert checker.check(tmp_path, entry) == []


def test_dirty_file_fails_for_a_new_unwrapped_string(tmp_path):
    write(tmp_path, "example/views.py", 'messages.success(request, "Neu")\n')

    [finding] = checker.check(tmp_path, "")

    assert finding.path == "example/views.py"
    assert finding.area == "python"
    assert finding.text == "Neu"


def test_allowlisted_file_passes_only_for_the_exact_candidate(tmp_path):
    write(
        tmp_path,
        "example/views.py",
        'messages.success(request, "Gespeichert")\n'
        'messages.error(request, "Fehler")\n',
    )
    entry = 'example/views.py\tpython\t"Gespeichert"\tlegacy baseline\n'

    [finding] = checker.check(tmp_path, entry)

    assert finding.text == "Fehler"


@pytest.mark.parametrize("error", [OSError("unreadable"), UnicodeError("invalid utf8")])
def test_inventory_exclusions_and_unreadable_files_are_skipped(
    tmp_path, monkeypatch, error
):
    write(tmp_path, "example/views.py", 'messages.success(request, "Visible")\n')
    write(
        tmp_path, "example/tests/test_views.py", 'messages.error(request, "Ignored")\n'
    )
    write(tmp_path, "example/not_python.txt", 'messages.error(request, "Ignored")\n')
    unreadable = tmp_path / "example/unreadable.py"
    unreadable.write_text('messages.error(request, "Ignored")\n', encoding="utf-8")
    original_read = checker.i18n_inventory._read_source

    def read_source(path):
        if path == unreadable:
            raise type(error)(*error.args)
        return original_read(path)

    monkeypatch.setattr(checker.i18n_inventory, "_read_source", read_source)
    hidden = tmp_path / "example/.private"
    hidden.mkdir()
    write(hidden, "ignored.py", 'messages.error(request, "Ignored")\n')
    if hasattr(os, "symlink"):
        (tmp_path / "example/link.py").symlink_to(tmp_path / "example/views.py")
        (tmp_path / "example/link-dir").symlink_to(hidden, target_is_directory=True)

    assert [(item.path, item.text) for item in checker.candidates(tmp_path)] == [
        ("example/views.py", "Visible")
    ]


def test_allowlist_parser_ignores_comments_and_rejects_bad_entries():
    assert checker.parse_allowlist("\n# reviewed\n\n") == set()
    assert checker.parse_allowlist('a.py\tpython\t"Text"\treason\n') == {
        ("a.py", "python", "Text")
    }
    for value in (
        'a.py\tpython\t"Text"\n',
        "a.py\tpython\tnot-json\treason\n",
        "a.py\tpython\t[]\treason\n",
        'a.py\ttemplate\t"Text"\treason\n',
    ):
        with pytest.raises(ValueError):
            checker.parse_allowlist(value)


def test_allowlist_parser_rejects_duplicate_keys():
    duplicate_entries = (
        'a.py\tpython\t"Text"\tfirst review\n' 'a.py\tpython\t"Text"\tsecond review\n'
    )

    with pytest.raises(ValueError, match="duplicate"):
        checker.parse_allowlist(duplicate_entries)


def test_check_rejects_stale_allowlist_entries(tmp_path):
    write(tmp_path, "example/views.py", 'messages.success(request, "Current")\n')
    stale_entry = 'example/views.py\tpython\t"Removed"\treviewed baseline\n'

    with pytest.raises(ValueError, match="stale"):
        checker.check(tmp_path, stale_entry)


def test_main_handles_clean_dirty_and_missing_allowlists(tmp_path, capsys):
    write(tmp_path, "example/views.py", 'messages.success(request, "New")\n')
    allowlist = tmp_path / "allowlist.txt"
    assert checker.main(["--root", str(tmp_path), "--allowlist", str(allowlist)]) == 1
    assert "FAILED: 1" in capsys.readouterr().out
    allowlist.write_text(
        'example/views.py\tpython\t"New"\treviewed\n', encoding="utf-8"
    )
    assert checker.main(["--root", str(tmp_path), "--allowlist", str(allowlist)]) == 0
    assert "passed" in capsys.readouterr().out


def test_main_reports_invalid_root_allowlist_read_and_format_errors(tmp_path, capsys):
    not_directory = tmp_path / "missing"
    assert checker.main(["--root", str(not_directory)]) == 2
    assert "not a directory" in capsys.readouterr().out

    allowlist_directory = tmp_path / "directory-allowlist"
    allowlist_directory.mkdir()
    assert (
        checker.main(["--root", str(tmp_path), "--allowlist", str(allowlist_directory)])
        == 2
    )
    assert "cannot read allowlist" in capsys.readouterr().out

    malformed = tmp_path / "malformed.txt"
    malformed.write_text("bad entry\n", encoding="utf-8")
    assert checker.main(["--root", str(tmp_path), "--allowlist", str(malformed)]) == 2
    assert "must have path" in capsys.readouterr().out


def test_update_allowlist_with_no_new_candidates_prints_that_fact(tmp_path, capsys):
    write(tmp_path, "example/views.py", 'messages.success(request, "New")\n')
    allowlist = tmp_path / "allowlist.txt"
    allowlist.write_text(
        'example/views.py\tpython\t"New"\treviewed\n', encoding="utf-8"
    )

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
    assert "No new candidates." in capsys.readouterr().out


def test_script_main_guard_runs(monkeypatch, tmp_path):
    write(tmp_path, "example/views.py", "pass\n")
    allowlist = tmp_path / "allowlist.txt"
    allowlist.write_text("", encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        [str(SCRIPT), "--root", str(tmp_path), "--allowlist", str(allowlist)],
    )

    with pytest.raises(SystemExit, match="0"):
        runpy.run_path(str(SCRIPT), run_name="__main__")


def test_script_entrypoint_runs_as_a_program(tmp_path):
    write(tmp_path, "example/views.py", "pass\n")
    allowlist = tmp_path / "allowlist.txt"
    allowlist.write_text("", encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--root",
            str(tmp_path),
            "--allowlist",
            str(allowlist),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr


def test_update_allowlist_deduplicates_occurrences_without_writing(tmp_path, capsys):
    write(
        tmp_path,
        "example/views.py",
        'messages.success(request, "Neu")\nmessages.error(request, "Neu")\n',
    )
    allowlist = tmp_path / "allowlist.txt"
    allowlist.write_text("", encoding="utf-8")

    result = checker.main(
        ["--root", str(tmp_path), "--allowlist", str(allowlist), "--update-allowlist"]
    )

    output = capsys.readouterr().out
    assert result == 0
    assert output.count('example/views.py\tpython\t"Neu"') == 1
    assert allowlist.read_text(encoding="utf-8") == ""
