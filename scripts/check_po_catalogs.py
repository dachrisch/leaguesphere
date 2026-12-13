#!/usr/bin/env python3
"""Validate every backend gettext catalog without third-party parsers.

Rules enforced for the root catalog (owned by ``league_manager``) and for
every ``<app>/locale/`` catalog:

- no fuzzy entry except the header;
- every msgid has a non-empty German and a non-empty English translation;
- a msgid that already looks like a dotted key (``app.area.name``) must
  start with its owning app label. German prose msgids are legacy-valid.

Missing translations may only be excused through the shrink-only
``scripts/i18n_catalog_allowlist.txt``: an entry that no longer matches a
finding fails the check, so the list can never grow stale.
"""

from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

LANGUAGES = ("de", "en")
ROOT_OWNER = "league_manager"
DEFAULT_ALLOWLIST = Path(__file__).resolve().with_name("i18n_catalog_allowlist.txt")
_DOTTED_KEY_PREFIX = re.compile(r"^([a-z][a-z0-9_]*)(?:\.[A-Za-z0-9_]+)+(?=$|[ %(])")
_IGNORED_DIRECTORY_NAMES = {
    ".git",
    ".worktrees",
    ".venv",
    "venv",
    "node_modules",
    "dist",
    "htmlcov",
    "coverage",
}


@dataclass
class Entry:
    line: int
    msgctxt: str | None = None
    msgid: str = ""
    msgid_plural: str | None = None
    msgstr: dict[int, str] | None = None
    fuzzy: bool = False

    def __post_init__(self) -> None:
        if self.msgstr is None:
            self.msgstr = {}

    @property
    def is_header(self) -> bool:
        return not self.msgid and not self.msgctxt

    @property
    def key(self) -> str:
        if self.msgctxt:
            return f"{self.msgctxt}\x04{self.msgid}"
        return self.msgid

    def translation_missing(self) -> bool:
        if not self.msgstr:
            return True
        if self.msgid_plural is not None:
            # German and English both have two plural forms; every defined
            # form must be filled and neither form may be missing.
            return (
                0 not in self.msgstr
                or 1 not in self.msgstr
                or any(not value for value in self.msgstr.values())
            )
        return not self.msgstr.get(0, "")


def _unquote(line: str, path: Path, lineno: int) -> str:
    try:
        value = ast.literal_eval(line)
    except (SyntaxError, ValueError) as error:
        raise ValueError(f"{path}:{lineno}: bad quoted string {line!r}") from error
    if not isinstance(value, str):
        raise ValueError(f"{path}:{lineno}: not a string: {line!r}")
    return value


def parse_po(path: Path) -> list[Entry]:
    """Parse active entries of one .po file (obsolete ``#~`` blocks ignored)."""
    entries: list[Entry] = []
    entry: Entry | None = None
    field: tuple[str, int] | None = None
    pending_fuzzy = False

    def finish() -> None:
        nonlocal entry, pending_fuzzy
        if entry is not None:
            entry.fuzzy = pending_fuzzy
            entries.append(entry)
        entry = None
        pending_fuzzy = False

    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line:
            finish()
            field = None
            continue
        if line.startswith("#~"):
            continue
        if line.startswith("#"):
            if line.startswith("#,") and "fuzzy" in line:
                pending_fuzzy = True
            continue
        if line.startswith("msgctxt "):
            if entry is not None and entry.msgstr:
                finish()
            entry = entry or Entry(line=lineno)
            entry.msgctxt = _unquote(line[len("msgctxt ") :], path, lineno)
            field = ("msgctxt", 0)
        elif line.startswith("msgid_plural "):
            if entry is None:
                raise ValueError(f"{path}:{lineno}: msgid_plural without msgid")
            entry.msgid_plural = _unquote(line[len("msgid_plural ") :], path, lineno)
            field = ("msgid_plural", 0)
        elif line.startswith("msgid "):
            if entry is not None and entry.msgstr:
                finish()
            entry = entry or Entry(line=lineno)
            entry.msgid = _unquote(line[len("msgid ") :], path, lineno)
            field = ("msgid", 0)
        elif line.startswith("msgstr["):
            index_text, _, quoted = line[len("msgstr[") :].partition("] ")
            if entry is None:
                raise ValueError(f"{path}:{lineno}: msgstr without msgid")
            entry.msgstr[int(index_text)] = _unquote(quoted, path, lineno)
            field = ("msgstr", int(index_text))
        elif line.startswith("msgstr "):
            if entry is None:
                raise ValueError(f"{path}:{lineno}: msgstr without msgid")
            entry.msgstr[0] = _unquote(line[len("msgstr ") :], path, lineno)
            field = ("msgstr", 0)
        elif line.startswith('"'):
            if entry is None or field is None:
                raise ValueError(f"{path}:{lineno}: continuation without field")
            name, index = field
            value = _unquote(line, path, lineno)
            if name == "msgid":
                entry.msgid += value
            elif name == "msgid_plural":
                entry.msgid_plural = (entry.msgid_plural or "") + value
            elif name == "msgctxt":
                entry.msgctxt = (entry.msgctxt or "") + value
            else:
                entry.msgstr[index] = entry.msgstr.get(index, "") + value
        else:
            raise ValueError(f"{path}:{lineno}: unsupported line {raw!r}")
    finish()
    return entries


def dotted_key_prefix(msgid: str) -> str | None:
    """Return the app prefix of a dotted-key msgid, or None for prose.

    A key may carry placeholders or a plural suffix after the key proper
    (``gamedays.detail.team_saved %(name)s``), so only the leading dotted
    prefix is matched; it must end at a word boundary (end, space or a
    ``%(`` placeholder) so prose such as ``z.B. gespeichert`` stays
    legacy-valid.
    """
    match = _DOTTED_KEY_PREFIX.match(msgid)
    return match.group(1) if match else None


def catalog_locations(root: Path) -> list[Path]:
    """Return root ``locale/`` plus every top-level ``<app>/locale/``."""
    locations: list[Path] = []
    root_locale = root / "locale"
    if root_locale.is_dir():
        locations.append(root_locale)
    for child in sorted(root.iterdir()):
        if (
            child.is_dir()
            and not child.name.startswith(".")
            and child.name not in _IGNORED_DIRECTORY_NAMES
            and (child / "locale").is_dir()
        ):
            locations.append(child / "locale")
    return locations


def owner_label(root: Path, locale: Path) -> str:
    return ROOT_OWNER if locale == root / "locale" else locale.parent.name


@dataclass(frozen=True)
class Finding:
    path: str
    language: str
    msgid: str
    kind: str
    line: int

    @property
    def allowlistable(self) -> bool:
        return self.kind == "empty"

    def key(self) -> tuple[str, str, str]:
        return self.path, self.language, self.msgid

    def allowlist_line(self, reason: str = "") -> str:
        return (
            f"{self.path}\t{self.language}\t"
            f"{json.dumps(self.msgid, ensure_ascii=False)}\t{reason}"
        )


def _relative(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def check_catalog(root: Path, locale: Path) -> list[Finding]:
    """Return every finding for one locale directory."""
    owner = owner_label(root, locale)
    findings: list[Finding] = []
    entries: dict[str, dict[str, Entry]] = {}
    for language in LANGUAGES:
        path = locale / language / "LC_MESSAGES" / "django.po"
        if not path.is_file():
            entries[language] = {}
            continue
        entries[language] = {
            entry.key: entry for entry in parse_po(path) if not entry.is_header
        }
        for entry in entries[language].values():
            relative = _relative(path, root)
            if entry.fuzzy:
                findings.append(
                    Finding(relative, language, entry.key, "fuzzy", entry.line)
                )
            match = dotted_key_prefix(entry.msgid)
            if match and match != owner:
                findings.append(
                    Finding(relative, language, entry.key, "ownership", entry.line)
                )

    keys = set(entries["de"]) | set(entries["en"])
    for key in sorted(keys):
        for language in LANGUAGES:
            entry = entries[language].get(key)
            if entry is not None and not entry.translation_missing():
                continue
            path = locale / language / "LC_MESSAGES" / "django.po"
            line = entry.line if entry is not None else 0
            findings.append(
                Finding(_relative(path, root), language, key, "empty", line)
            )
    return findings


def parse_allowlist(content: str) -> set[tuple[str, str, str]]:
    """Read exact allowlist entries; each nonempty line needs a reason."""
    entries: set[tuple[str, str, str]] = set()
    for line_number, line in enumerate(content.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        fields = line.split("\t", 3)
        if len(fields) != 4 or not fields[3].strip():
            raise ValueError(
                f"allowlist line {line_number} must have "
                "path, language, JSON msgid, and reason"
            )
        try:
            msgid = json.loads(fields[2])
        except json.JSONDecodeError as error:
            raise ValueError(
                f"allowlist line {line_number} has invalid JSON msgid"
            ) from error
        if not isinstance(msgid, str) or fields[1] not in LANGUAGES:
            raise ValueError(
                f"allowlist line {line_number} must describe a de/en msgid"
            )
        entry = (fields[0], fields[1], msgid)
        if entry in entries:
            raise ValueError(
                f"allowlist line {line_number} duplicates an earlier entry"
            )
        entries.add(entry)
    return entries


def check(root: Path, allowlist_text: str) -> list[Finding]:
    """Return unexcused findings and reject stale allowlist entries."""
    root = Path(root).resolve()
    allowed = parse_allowlist(allowlist_text)
    findings: list[Finding] = []
    for locale in catalog_locations(root):
        findings.extend(check_catalog(root, locale))
    current = {finding.key() for finding in findings if finding.allowlistable}
    stale = sorted(allowed - current)
    if stale:
        details = ", ".join(f"{path}: {msgid!r}" for path, _language, msgid in stale)
        raise ValueError(f"stale allowlist entries: {details}")
    return [finding for finding in findings if finding.key() not in allowed]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--allowlist", type=Path, default=DEFAULT_ALLOWLIST)
    parser.add_argument(
        "--update-allowlist",
        action="store_true",
        help="print unexcused findings in allowlist format; never write files",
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
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}")
        return 2

    if args.update_allowlist:
        print("New findings (not written):")
        seen = set()
        for finding in findings:
            if finding.key() in seen:
                continue
            seen.add(finding.key())
            print(finding.allowlist_line())
        if not seen:
            print("No new findings.")
        return 0

    if findings:
        print(f"FAILED: {len(findings)} catalog finding(s):")
        for finding in findings:
            location = f"{finding.path}:{finding.line}"
            print(f"{location}: {finding.kind} [{finding.language}] {finding.msgid!r}")
        return 1
    print("i18n catalog check passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
