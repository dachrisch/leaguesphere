#!/usr/bin/env python3
"""Regenerate and compile the backend gettext catalogs, app by app.

The project catalog for ``league_manager`` stays in the root ``locale/``
directory (``LOCALE_PATHS``). Every other Django app owns its catalog at
``<app>/locale/``: the command runs ``makemessages`` with the app directory
as the working directory so the extracted strings land there.

The generated catalogs are normalized so a pure refactor does not churn
them: source locations are omitted (``--no-location``), obsolete entries
are removed, and the ``POT-Creation-Date`` header is replaced with a fixed
sentinel. ``--check`` regenerates in place, reports whether anything would
change, and restores the previous catalog contents.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import subprocess
import sys

ROOT_APP = "league_manager"
LANGUAGES = ("de", "en")
IGNORES = (
    "node_modules",
    ".venv",
    ".install",
    "htmlcov",
    "coverage",
    "*/coverage/*",
    ".worktrees",
    "venv",
    "dist",
)
POT_CREATION_DATE = "1970-01-01 00:00+0000"
_POT_CREATION_RE = re.compile(r'^"POT-Creation-Date:.*\\n"$', re.MULTILINE)
_CATALOG_SUFFIXES = (".po", ".pot")


def discover_apps(root: Path) -> list[str]:
    """Return the app labels that can own a catalog, root app first."""
    apps = {ROOT_APP}
    for entry in sorted(root.iterdir()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        if (entry / "apps.py").is_file() or (entry / "locale").is_dir():
            apps.add(entry.name)
    return sorted(apps)


def select_apps(
    root: Path,
    *,
    all_apps: bool = False,
    apps: list[str] | None = None,
    existing: bool = False,
) -> list[str]:
    """The apps this run touches; ``existing`` skips apps without a catalog.

    A branch that adds an app's first catalog (an unmerged i18n lane) must not
    make the always-on CI check fail on master, where the catalog does not
    exist yet: the guard only verifies catalogs that are committed.
    """
    selected = discover_apps(root) if all_apps else list(apps or [])
    if existing:
        return [app for app in selected if locale_directory(root, app).is_dir()]
    return selected


def app_directory(root: Path, app: str) -> Path:
    return root if app == ROOT_APP else root / app


def locale_directory(root: Path, app: str) -> Path:
    """Root ``locale/`` for league_manager, ``<app>/locale/`` otherwise."""
    return app_directory(root, app) / "locale"


def catalog_paths(root: Path, app: str) -> list[Path]:
    return [
        locale_directory(root, app) / language / "LC_MESSAGES" / "django.po"
        for language in LANGUAGES
    ]


def _ignore_arguments() -> list[str]:
    arguments: list[str] = []
    for pattern in IGNORES:
        arguments.extend(["--ignore", pattern])
    return arguments


def _root_app_ignore_arguments(root: Path) -> list[str]:
    """Ignore the contents of every top-level directory except the root app's.

    The patterns are anchored with ``/**``: a bare directory name would also
    match same-named nested directories (a top-level ``tests/`` would hide
    ``league_manager/tests/``), because makemessages matches both the full
    path and the basename - and Django strips a trailing ``/*`` back to the
    bare name.
    """
    arguments: list[str] = []
    for entry in sorted(root.iterdir()):
        if entry.is_dir() and entry.name != ROOT_APP and not entry.name.startswith("."):
            arguments.extend(["--ignore", f"{entry.name}/**"])
    return arguments


def makemessages_command(root: Path, app: str) -> list[str]:
    command = [
        sys.executable,
        str(root / "manage.py"),
        "makemessages",
        *[argument for language in LANGUAGES for argument in ("-l", language)],
        "--no-location",
        "--no-obsolete",
        *_ignore_arguments(),
    ]
    if app == ROOT_APP:
        # Scan only league_manager: the project catalog must not absorb
        # strings from apps that own their own locale directory. makemessages
        # has no app argument, so the siblings are excluded as directories.
        command.extend(_root_app_ignore_arguments(root))
    return command


def compilemessages_command(root: Path, app: str) -> list[str]:
    return [
        sys.executable,
        str(root / "manage.py"),
        "compilemessages",
        *[argument for language in LANGUAGES for argument in ("-l", language)],
        *_ignore_arguments(),
    ]


def command_cwd(root: Path, app: str) -> Path:
    return app_directory(root, app)


def normalize_header(content: str) -> str:
    """Replace the timestamp header so extraction output is deterministic."""
    replacement = f'"POT-Creation-Date: {POT_CREATION_DATE}\\n"'
    return _POT_CREATION_RE.sub(lambda _match: replacement, content)


def _snapshot(directory: Path) -> dict[Path, bytes]:
    if not directory.is_dir():
        return {}
    return {
        path: path.read_bytes()
        for path in sorted(directory.rglob("*"))
        if path.is_file() and path.suffix in _CATALOG_SUFFIXES
    }


def _restore(directory: Path, snapshot: dict[Path, bytes]) -> None:
    current = _snapshot(directory)
    for path in current:
        if path not in snapshot:
            path.unlink()
    for path, content in snapshot.items():
        if current.get(path) != content:
            path.write_bytes(content)


def run_command(command: list[str], cwd: Path) -> None:
    subprocess.run(command, cwd=cwd, check=True)


def update_app(
    root: Path,
    app: str,
    *,
    check: bool = False,
    compile_catalogs: bool = True,
    run=run_command,
) -> list[Path]:
    """Regenerate one app's catalog; return the paths that would/did change.

    In ``check`` mode the catalogs are restored before returning, so the
    returned list is the drift report instead of the written changes.
    """
    root = Path(root)
    directory = app_directory(root, app)
    if not directory.is_dir():
        raise ValueError(f"not a directory: {directory}")

    locale = locale_directory(root, app)
    created_locale = False
    if not locale.is_dir():
        locale.mkdir(parents=True)
        created_locale = True

    before = _snapshot(locale)
    changed: list[Path] = []
    try:
        run(makemessages_command(root, app), cwd=command_cwd(root, app))
        for path in catalog_paths(root, app):
            if path.is_file():
                content = path.read_text(encoding="utf-8")
                normalized = normalize_header(content)
                if normalized != content:
                    path.write_text(normalized, encoding="utf-8")
        after = _snapshot(locale)
        changed = sorted(
            path
            for path in set(before) | set(after)
            if before.get(path) != after.get(path)
        )
        if check:
            return changed
        if compile_catalogs and any(
            path.is_file() for path in catalog_paths(root, app)
        ):
            run(compilemessages_command(root, app), cwd=command_cwd(root, app))
        return changed
    finally:
        if check:
            _restore(locale, before)
        if created_locale and locale.is_dir() and not any(locale.iterdir()):
            locale.rmdir()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--app", action="append", help="app label (repeatable)")
    selection.add_argument("--all", action="store_true", help="every app")
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail when regeneration would change a catalog; write nothing",
    )
    parser.add_argument(
        "--existing",
        action="store_true",
        help="only apps that already have a locale/ directory",
    )
    parser.add_argument(
        "--no-compile",
        action="store_true",
        help="only regenerate the .po files, skip compilemessages",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="repository root (default: the checkout containing this script)",
    )
    args = parser.parse_args(argv)

    root = args.root.resolve()
    if not (root / "manage.py").is_file():
        print(f"ERROR: no manage.py in {root}")
        return 2

    apps = select_apps(
        root,
        all_apps=args.all,
        apps=args.app,
        existing=args.existing,
    )
    drift: list[Path] = []
    for app in apps:
        try:
            changed = update_app(
                root,
                app,
                check=args.check,
                compile_catalogs=not args.no_compile,
            )
        except (OSError, subprocess.CalledProcessError, ValueError) as error:
            print(f"ERROR: {app}: {error}")
            return 2
        drift.extend(changed)
        suffix = f" ({len(changed)} file(s))" if changed else ""
        print(f"{app}: {'drift' if args.check else 'updated'}{suffix}")

    if args.check and drift:
        print("Catalog drift detected; run scripts/update_i18n_catalogs.py --all:")
        for path in drift:
            print(f"  {path.relative_to(root).as_posix()}")
        return 1
    if args.check:
        print("Catalogs are up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
