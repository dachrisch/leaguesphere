#!/usr/bin/env python3
"""Check the Architecture Decision Record index and status headers.

Every ``docs/topics/architecture/adr/*.md`` (except the index itself) must
declare an allowed ``## Status`` and be linked from ``adr/README.md``; every
link in the index must resolve. Number gaps are allowed. Stdlib only.

Usage::

    python3 scripts/check_adr_index.py [--root .]
"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys

ADR_DIR = "docs/topics/architecture/adr"
INDEX = "README.md"
ALLOWED_STATUS = {
    "Accepted",
    "Proposed",
    "Rejected",
    "Superseded",
    "Deprecated",
}
STATUS_RE = re.compile(r"^##\s+Status\s*$(.*?)(?=^##\s|\Z)", re.M | re.S)
STATUS_WORD_RE = re.compile(r"\*\*([A-Za-z]+)")
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def adr_files(adr_dir):
    return sorted(p for p in adr_dir.glob("*.md") if p.name != INDEX)


def status_of(text):
    match = STATUS_RE.search(text)
    if not match:
        return None
    word = STATUS_WORD_RE.search(match.group(1))
    return word.group(1) if word else None


def index_links(index_path):
    return {
        link.split("#")[0]
        for link in LINK_RE.findall(index_path.read_text(encoding="utf-8"))
        if link and "://" not in link
    }


def check(root):
    adr_dir = pathlib.Path(root) / ADR_DIR
    index = adr_dir / INDEX
    problems = []
    if not adr_dir.is_dir():
        return [f"missing ADR directory: {adr_dir}"]
    if not index.is_file():
        return [f"missing ADR index: {index}"]

    links = index_links(index)
    for adr in adr_files(adr_dir):
        text = adr.read_text(encoding="utf-8")
        status = status_of(text)
        if status not in ALLOWED_STATUS:
            problems.append(
                f"{adr.name}: missing or invalid Status"
                f" (found {status!r}; allowed {sorted(ALLOWED_STATUS)})"
            )
        if adr.name not in links:
            problems.append(f"{adr.name}: not linked from {INDEX}")
    for link in sorted(links):
        if not (adr_dir / link).is_file():
            problems.append(f"{INDEX}: broken link {link!r}")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    args = parser.parse_args(argv)
    problems = check(args.root)
    if problems:
        for problem in problems:
            print(f"ADR index: {problem}", file=sys.stderr)
        return 1
    count = len(adr_files(pathlib.Path(args.root) / ADR_DIR))
    print(f"ADR index OK: {count} ADRs, status and links valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
