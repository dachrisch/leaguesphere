from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "update_i18n_catalogs.py"
spec = importlib.util.spec_from_file_location("update_i18n_catalogs", SCRIPT)
updater = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = updater
spec.loader.exec_module(updater)

HEADER = 'msgid ""\nmsgstr ""\n"POT-Creation-Date: {date}\\n"\n'


def write(root: Path, relative: str, content: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_league_manager_scans_only_itself_and_writes_the_root_locale(tmp_path):
    (tmp_path / "manage.py").write_text("", encoding="utf-8")
    (tmp_path / "league_manager").mkdir()
    (tmp_path / "gamedays").mkdir()

    command = updater.makemessages_command(tmp_path, "league_manager")

    assert "league_manager" not in command
    index = command.index("gamedays/**")
    assert command[index - 1] == "--ignore"
    assert updater.command_cwd(tmp_path, "league_manager") == tmp_path
    assert updater.locale_directory(tmp_path, "league_manager") == tmp_path / "locale"
    assert updater.catalog_paths(tmp_path, "league_manager") == [
        tmp_path / "locale/de/LC_MESSAGES/django.po",
        tmp_path / "locale/en/LC_MESSAGES/django.po",
    ]


def test_an_app_scans_from_its_own_directory_into_its_locale(tmp_path):
    (tmp_path / "manage.py").write_text("", encoding="utf-8")
    (tmp_path / "gamedays").mkdir()

    command = updater.makemessages_command(tmp_path, "gamedays")

    assert "gamedays" not in command
    assert updater.command_cwd(tmp_path, "gamedays") == tmp_path / "gamedays"
    assert updater.locale_directory(tmp_path, "gamedays") == (
        tmp_path / "gamedays/locale"
    )
    assert updater.catalog_paths(tmp_path, "gamedays") == [
        tmp_path / "gamedays/locale/de/LC_MESSAGES/django.po",
        tmp_path / "gamedays/locale/en/LC_MESSAGES/django.po",
    ]


def test_makemessages_always_passes_the_standard_ignores_and_no_location(tmp_path):
    command = updater.makemessages_command(tmp_path, "gamedays")

    assert "--no-location" in command
    assert "--no-obsolete" in command
    for pattern in updater.IGNORES:
        index = command.index(pattern)
        assert command[index - 1] == "--ignore"


def test_header_normalization_is_deterministic():
    content = HEADER.format(date="2026-12-12 23:36+0100") + '"Language: de\\n"\n'

    normalized = updater.normalize_header(content)

    assert "POT-Creation-Date: 1970-01-01 00:00+0000" in normalized
    assert "2026-12-12" not in normalized
    assert updater.normalize_header(normalized) == normalized


def fake_runner(writes: dict[Path, str]):
    calls: list[tuple[list[str], Path]] = []

    def run(command: list[str], cwd: Path) -> None:
        calls.append((command, cwd))
        if "makemessages" in command:
            for path, content in writes.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")

    return run, calls


def test_check_reports_drift_and_restores_the_catalog(tmp_path):
    (tmp_path / "manage.py").write_text("", encoding="utf-8")
    original = HEADER.format(date=updater.POT_CREATION_DATE)
    po = write(tmp_path, "locale/de/LC_MESSAGES/django.po", original)
    generated = (
        HEADER.format(date="2026-12-12 23:36+0100") + '\nmsgid "Hallo"\nmsgstr ""\n'
    )
    run, calls = fake_runner({po: generated})

    changed = updater.update_app(
        tmp_path,
        "league_manager",
        check=True,
        compile_catalogs=False,
        run=run,
    )

    assert changed == [po]
    assert po.read_text(encoding="utf-8") == original
    assert not any("compilemessages" in command for command, _cwd in calls)


def test_check_without_drift_returns_no_paths(tmp_path):
    (tmp_path / "manage.py").write_text("", encoding="utf-8")
    original = HEADER.format(date=updater.POT_CREATION_DATE)
    po = write(tmp_path, "locale/de/LC_MESSAGES/django.po", original)
    run, _calls = fake_runner({po: original})

    assert (
        updater.update_app(
            tmp_path,
            "league_manager",
            check=True,
            compile_catalogs=False,
            run=run,
        )
        == []
    )


def test_app_run_creates_its_locale_and_compiles_the_touched_catalog(tmp_path):
    (tmp_path / "manage.py").write_text("", encoding="utf-8")
    (tmp_path / "gamedays").mkdir()
    po = tmp_path / "gamedays/locale/de/LC_MESSAGES/django.po"
    run, calls = fake_runner({po: HEADER.format(date=updater.POT_CREATION_DATE)})

    updater.update_app(tmp_path, "gamedays", run=run)

    assert calls[0][1] == tmp_path / "gamedays"
    assert po.is_file()
    assert "compilemessages" in calls[-1][0]
    assert calls[-1][1] == tmp_path / "gamedays"


def test_no_compile_skips_compilemessages(tmp_path):
    (tmp_path / "manage.py").write_text("", encoding="utf-8")
    po = tmp_path / "locale/de/LC_MESSAGES/django.po"
    run, calls = fake_runner({po: HEADER.format(date=updater.POT_CREATION_DATE)})

    updater.update_app(tmp_path, "league_manager", compile_catalogs=False, run=run)

    assert [command for command, _cwd in calls if "compilemessages" in command] == []


def test_main_check_exits_nonzero_on_drift(tmp_path, monkeypatch):
    (tmp_path / "manage.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(updater, "update_app", lambda *_args, **_kwargs: [tmp_path])

    code = updater.main(
        ["--app", "league_manager", "--check", "--no-compile", "--root", str(tmp_path)]
    )

    assert code == 1


def test_discover_apps_finds_the_root_app_configs_and_locale_dirs(tmp_path):
    (tmp_path / "league_manager").mkdir()
    (tmp_path / "gamedays").mkdir()
    (tmp_path / "gamedays/apps.py").write_text("", encoding="utf-8")
    (tmp_path / "teammanager").mkdir()
    (tmp_path / "teammanager/locale").mkdir(parents=True)
    (tmp_path / "docs").mkdir()
    (tmp_path / ".hidden").mkdir()
    (tmp_path / "README.md").write_text("", encoding="utf-8")

    assert updater.discover_apps(tmp_path) == [
        "gamedays",
        "league_manager",
        "teammanager",
    ]


def test_snapshot_ignores_missing_dirs_directories_and_other_suffixes(tmp_path):
    assert updater._snapshot(tmp_path / "missing") == {}

    (tmp_path / "a.po").write_text("po", encoding="utf-8")
    (tmp_path / "b.txt").write_text("txt", encoding="utf-8")
    (tmp_path / "c.po").mkdir()

    assert list(updater._snapshot(tmp_path)) == [tmp_path / "a.po"]


def test_restore_deletes_new_files_and_rewrites_changed_content(tmp_path):
    changed = tmp_path / "changed.po"
    changed.write_text("new", encoding="utf-8")
    same = tmp_path / "same.po"
    same.write_text("same", encoding="utf-8")
    extra = tmp_path / "extra.po"
    extra.write_text("extra", encoding="utf-8")

    updater._restore(tmp_path, {changed: b"old", same: b"same"})

    assert changed.read_text(encoding="utf-8") == "old"
    assert same.read_text(encoding="utf-8") == "same"
    assert not extra.exists()


def test_update_app_rejects_a_missing_directory(tmp_path):
    with pytest.raises(ValueError, match="not a directory"):
        updater.update_app(tmp_path, "gamedays", run=lambda *_a, **_k: None)


def test_update_app_removes_an_empty_locale_dir_it_created(tmp_path):
    (tmp_path / "manage.py").write_text("", encoding="utf-8")
    (tmp_path / "gamedays").mkdir()
    calls: list[list[str]] = []

    updater.update_app(
        tmp_path,
        "gamedays",
        run=lambda command, cwd: calls.append(command),
    )

    assert calls and "makemessages" in calls[0]
    assert not (tmp_path / "gamedays/locale").exists()


def test_main_requires_manage_py(tmp_path, capsys):
    assert updater.main(["--app", "league_manager", "--root", str(tmp_path)]) == 2
    assert "no manage.py" in capsys.readouterr().out


def test_main_all_updates_every_discovered_app(tmp_path, monkeypatch):
    (tmp_path / "manage.py").write_text("", encoding="utf-8")
    (tmp_path / "league_manager").mkdir()
    monkeypatch.setattr(
        updater, "discover_apps", lambda _root: ["league_manager", "gamedays"]
    )
    seen: list[str] = []
    monkeypatch.setattr(
        updater,
        "update_app",
        lambda _root, app, **_kwargs: seen.append(app) or [],
    )

    assert updater.main(["--all", "--no-compile", "--root", str(tmp_path)]) == 0
    assert seen == ["league_manager", "gamedays"]


def test_main_reports_an_update_error(tmp_path, monkeypatch, capsys):
    (tmp_path / "manage.py").write_text("", encoding="utf-8")
    (tmp_path / "league_manager").mkdir()

    def fail(*_args, **_kwargs):
        raise OSError("boom")

    monkeypatch.setattr(updater, "update_app", fail)

    assert updater.main(["--app", "league_manager", "--root", str(tmp_path)]) == 2
    assert "ERROR: league_manager: boom" in capsys.readouterr().out


def test_main_check_without_drift_succeeds(tmp_path, monkeypatch, capsys):
    (tmp_path / "manage.py").write_text("", encoding="utf-8")
    (tmp_path / "league_manager").mkdir()
    monkeypatch.setattr(updater, "update_app", lambda *_a, **_k: [])

    assert (
        updater.main(["--app", "league_manager", "--check", "--root", str(tmp_path)])
        == 0
    )
    assert "Catalogs are up to date." in capsys.readouterr().out


def test_existing_filters_out_an_app_without_a_catalog(tmp_path):
    (tmp_path / "manage.py").write_text("", encoding="utf-8")
    (tmp_path / "gamedays/locale/de/LC_MESSAGES").mkdir(parents=True)
    (tmp_path / "roster").mkdir()
    (tmp_path / "roster/apps.py").write_text("", encoding="utf-8")

    assert set(updater.discover_apps(tmp_path)) >= {"gamedays", "roster"}
    selected = updater.select_apps(tmp_path, all_apps=True, existing=True)

    assert "gamedays" in selected
    assert "roster" not in selected


def test_existing_also_applies_to_explicit_apps(tmp_path):
    (tmp_path / "manage.py").write_text("", encoding="utf-8")
    (tmp_path / "gamedays/locale/de/LC_MESSAGES").mkdir(parents=True)
    (tmp_path / "roster").mkdir()

    assert updater.select_apps(
        tmp_path, apps=["gamedays", "roster"], existing=True
    ) == ["gamedays"]
