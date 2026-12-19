#!/usr/bin/env python3
"""Fail when a frontend app's German and English catalogs have different keys.

Discovers every top-level app with ``src/i18n/locales`` and mirrors
``packages/ls-i18n/scripts/check-parity.mjs``: for every namespace the leaf-key
sets of ``de`` and ``en`` must be identical. An app without catalogs is
skipped, so a new app is covered the moment its catalogs land - master does not
fail for a catalog that only exists on an unmerged branch.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

CATALOG_PATH = ("src", "i18n", "locales")
SOURCE_LANGUAGE = "de"
TARGET_LANGUAGE = "en"


def flatten_keys(
    value: object, prefix: str = "", keys: list[str] | None = None
) -> list[str]:
    """Collect every leaf key of a nested catalog, joined with dots."""
    keys = [] if keys is None else keys
    if isinstance(value, dict):
        for key, child in value.items():
            flatten_keys(child, f"{prefix}.{key}" if prefix else key, keys)
    else:
        keys.append(prefix)
    return keys


def compare_catalogs(source: object, target: object) -> tuple[list[str], list[str]]:
    """Keys missing in the target, then keys only the target has."""
    source_keys = set(flatten_keys(source))
    target_keys = set(flatten_keys(target))
    return sorted(source_keys - target_keys), sorted(target_keys - source_keys)


def read_app_catalogs(app: Path) -> dict[str, dict[str, object]]:
    """``{locale: {namespace: catalog}}`` for one app."""
    base = app.joinpath(*CATALOG_PATH)
    catalogs: dict[str, dict[str, object]] = {}
    for language in (SOURCE_LANGUAGE, TARGET_LANGUAGE):
        directory = base / language
        catalogs[language] = (
            {
                path.stem: json.loads(path.read_text(encoding="utf-8"))
                for path in sorted(directory.glob("*.json"))
            }
            if directory.is_dir()
            else {}
        )
    return catalogs


def discover_apps(root: Path) -> list[Path]:
    """Every top-level app directory that has German frontend catalogs."""
    return sorted(
        entry
        for entry in root.iterdir()
        if entry.is_dir() and (entry.joinpath(*CATALOG_PATH) / SOURCE_LANGUAGE).is_dir()
    )


def check_app(app: Path) -> list[str]:
    """Every parity problem of one app, as printable lines."""
    catalogs = read_app_catalogs(app)
    problems: list[str] = []
    namespaces = sorted(set(catalogs[SOURCE_LANGUAGE]) | set(catalogs[TARGET_LANGUAGE]))
    for namespace in namespaces:
        missing_in_target, missing_in_source = compare_catalogs(
            catalogs[SOURCE_LANGUAGE].get(namespace, {}),
            catalogs[TARGET_LANGUAGE].get(namespace, {}),
        )
        for key in missing_in_target:
            problems.append(f"{app.name}/{namespace}: missing in en: {key}")
        for key in missing_in_source:
            problems.append(f"{app.name}/{namespace}: missing in de: {key}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="repository root (default: the checkout containing this script)",
    )
    parser.add_argument(
        "apps",
        nargs="*",
        help="app directories (default: every app with frontend catalogs)",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    apps = [root / name for name in args.apps] if args.apps else discover_apps(root)

    problems: list[str] = []
    checked = 0
    for app in apps:
        if not (app.joinpath(*CATALOG_PATH) / SOURCE_LANGUAGE).is_dir():
            print(f"{app.name}: no {SOURCE_LANGUAGE} catalogs, skipped")
            continue
        checked += 1
        app_problems = check_app(app)
        problems.extend(app_problems)
        print(f"{app.name}: {'OK' if not app_problems else 'MISMATCH'}")

    if problems:
        print("\n".join(problems))
        return 1
    print(f"i18n frontend parity OK ({checked} app(s)).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
