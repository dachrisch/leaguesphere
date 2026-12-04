#!/usr/bin/env python3
"""Keep the generated ls-client vocabulary in sync with the sport definition.

``packages/ls-client/src/vocabulary.ts`` is generated from
``gameevents/sport/flag_football_5v5.json`` by the package's Node script. CI
regenerates it and fails on any diff, so a rule/vocabulary change ships its
frontend constants in the same PR.

Usage::

    python scripts/check_generated_vocabulary.py            # check (CI)
    python scripts/check_generated_vocabulary.py --update   # regenerate
"""

from __future__ import annotations

import argparse
import difflib
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPORT_DEFINITION = ROOT / "gameevents" / "sport" / "flag_football_5v5.json"
GENERATOR = ROOT / "packages" / "ls-client" / "scripts" / "generate-vocabulary.mjs"
GENERATED_PATH = ROOT / "packages" / "ls-client" / "src" / "vocabulary.ts"


def generate_vocabulary(target: Path) -> None:
    """Write freshly generated TypeScript vocabulary to ``target``."""
    subprocess.run(
        ["node", str(GENERATOR), str(SPORT_DEFINITION), str(target)],
        cwd=ROOT,
        check=True,
    )


def unified_diff(committed: str, generated: str) -> str:
    """A readable diff between the committed and the regenerated module."""
    return "".join(
        difflib.unified_diff(
            committed.splitlines(keepends=True),
            generated.splitlines(keepends=True),
            fromfile="packages/ls-client/src/vocabulary.ts (committed)",
            tofile="packages/ls-client/src/vocabulary.ts (regenerated)",
        )
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--update",
        action="store_true",
        help="regenerate the committed module instead of checking it",
    )
    args = parser.parse_args(argv)

    if args.update:
        GENERATED_PATH.parent.mkdir(parents=True, exist_ok=True)
        generate_vocabulary(GENERATED_PATH)
        print(f"Wrote {GENERATED_PATH.relative_to(ROOT)}")
        return 0

    with tempfile.TemporaryDirectory() as tmp:
        generated_path = Path(tmp) / "vocabulary.ts"
        generate_vocabulary(generated_path)
        generated = generated_path.read_text(encoding="utf-8")

    committed = GENERATED_PATH.read_text(encoding="utf-8")
    if committed == generated:
        print("packages/ls-client/src/vocabulary.ts is up to date.")
        return 0

    print(unified_diff(committed, generated), file=sys.stderr)
    print(
        "Vocabulary drift: regenerate with "
        "`python scripts/check_generated_vocabulary.py --update` and commit the result.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
