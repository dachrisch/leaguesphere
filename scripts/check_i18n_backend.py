#!/usr/bin/env python3
"""Fail when backend Python user-facing strings are not wrapped or reviewed."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import i18n_inventory

DEFAULT_ALLOWLIST = Path(__file__).resolve().with_name("i18n_allowlist.txt")


@dataclass(frozen=True)
class Finding:
    path: str
    area: str
    text: str

    def key(self) -> tuple[str, str, str]:
        return self.path, self.area, self.text

    def allowlist_line(self, reason: str = "") -> str:
        return f"{self.path}\t{self.area}\t{json.dumps(self.text, ensure_ascii=False)}\t{reason}"


def candidates(root: Path) -> list[Finding]:
    """Return inventory-scanner candidates from Python files, without filtering text."""
    root = Path(root).resolve()
    found: list[Finding] = []
    for directory, subdirectories, filenames in os.walk(root, followlinks=False):
        current = Path(directory)
        subdirectories[:] = [
            name
            for name in subdirectories
            if name not in i18n_inventory.EXCLUDED_PARTS
            and not name.startswith(".")
            and not (current / name).is_symlink()
        ]
        for filename in sorted(filenames):
            path = current / filename
            if path.is_symlink() or path.suffix.lower() != ".py":
                continue
            relative = path.relative_to(root)
            if i18n_inventory._excluded(relative):
                continue
            try:
                source = i18n_inventory._read_source(path)
            except (OSError, UnicodeError):
                continue
            found.extend(
                Finding(relative.as_posix(), area, text)
                for area, text in i18n_inventory.scan_file(relative, source)
                if area == "python"
            )
    return found


def parse_allowlist(content: str) -> set[tuple[str, str, str]]:
    """Read exact candidate entries; each nonempty line needs a review reason."""
    entries: set[tuple[str, str, str]] = set()
    for line_number, line in enumerate(content.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        fields = line.split("\t", 3)
        if len(fields) != 4 or not fields[3].strip():
            raise ValueError(
                f"allowlist line {line_number} must have path, area, JSON text, and reason"
            )
        try:
            text = json.loads(fields[2])
        except json.JSONDecodeError as error:
            raise ValueError(
                f"allowlist line {line_number} has invalid JSON text"
            ) from error
        if not isinstance(text, str) or fields[1] != "python":
            raise ValueError(
                f"allowlist line {line_number} must describe a Python string"
            )
        entry = (fields[0], fields[1], text)
        if entry in entries:
            raise ValueError(
                f"allowlist line {line_number} duplicates an earlier entry"
            )
        entries.add(entry)
    return entries


def check(root: Path, allowlist_text: str) -> list[Finding]:
    """Find unreviewed candidates and reject reviewed entries that went stale."""
    allowed = parse_allowlist(allowlist_text)
    found = candidates(root)
    current_keys = {item.key() for item in found}
    stale_entries = sorted(allowed - current_keys)
    if stale_entries:
        details = ", ".join(f"{path}: {text!r}" for path, _area, text in stale_entries)
        raise ValueError(f"stale allowlist entries: {details}")
    return [item for item in found if item.key() not in allowed]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--allowlist", type=Path, default=DEFAULT_ALLOWLIST)
    parser.add_argument(
        "--update-allowlist",
        action="store_true",
        help="print unreviewed candidates in allowlist format; never write files",
    )
    args = parser.parse_args(argv)
    if not args.root.is_dir():
        print(f"ERROR: root is not a directory: {args.root}")
        return 2
    try:
        allowlist_text = args.allowlist.read_text(encoding="utf-8")
    except FileNotFoundError:
        allowlist_text = ""
    except OSError as error:
        print(f"ERROR: cannot read allowlist {args.allowlist}: {error}")
        return 2
    try:
        findings = check(args.root, allowlist_text)
    except ValueError as error:
        print(f"ERROR: {error}")
        return 2

    if args.update_allowlist:
        print("New candidates (not written):")
        seen = set()
        for item in findings:
            if item.key() in seen:
                continue
            seen.add(item.key())
            print(item.allowlist_line())
        if not seen:
            print("No new candidates.")
        return 0

    if findings:
        print(f"FAILED: {len(findings)} unwrapped candidate(s):")
        for item in findings:
            print(f"{item.path}: {item.text!r}")
        return 1
    print("i18n backend check passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
