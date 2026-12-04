#!/usr/bin/env python3
"""Keep ``schema/openapi.yaml`` in sync with the DRF views and serializers.

The committed document is the contract. Without this check a serializer change
could silently keep describing yesterday's payload; CI regenerates the schema
and fails on any diff, so the schema update must ship in the same PR.

Usage::

    python scripts/check_openapi_schema.py            # check (CI)
    python scripts/check_openapi_schema.py --update   # regenerate the file

The generator uses ``test_settings`` on purpose: generating a schema never
touches the database, and the sqlite settings module keeps the check runnable
without a MariaDB client. The document does not depend on the database backend.
"""

from __future__ import annotations

import argparse
import difflib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "schema" / "openapi.yaml"
SETTINGS_MODULE = "test_settings"


def generate_schema(target: Path) -> None:
    """Write a freshly generated schema to ``target``."""
    env = dict(os.environ, DJANGO_SETTINGS_MODULE=SETTINGS_MODULE)
    subprocess.run(
        [sys.executable, "manage.py", "spectacular", "--file", str(target)],
        cwd=ROOT,
        env=env,
        check=True,
    )


def unified_diff(committed: str, generated: str) -> str:
    """A readable diff between the committed and the regenerated document."""
    return "".join(
        difflib.unified_diff(
            committed.splitlines(keepends=True),
            generated.splitlines(keepends=True),
            fromfile="schema/openapi.yaml (committed)",
            tofile="schema/openapi.yaml (regenerated)",
        )
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--update",
        action="store_true",
        help="regenerate schema/openapi.yaml instead of checking it",
    )
    args = parser.parse_args(argv)

    if args.update:
        SCHEMA_PATH.parent.mkdir(parents=True, exist_ok=True)
        generate_schema(SCHEMA_PATH)
        print(f"Wrote {SCHEMA_PATH.relative_to(ROOT)}")
        return 0

    with tempfile.TemporaryDirectory() as tmp:
        generated_path = Path(tmp) / "openapi.yaml"
        generate_schema(generated_path)
        generated = generated_path.read_text(encoding="utf-8")

    committed = SCHEMA_PATH.read_text(encoding="utf-8")
    if committed == generated:
        print("schema/openapi.yaml is up to date.")
        return 0

    print(unified_diff(committed, generated), file=sys.stderr)
    print(
        "OpenAPI schema drift: regenerate with "
        "`python scripts/check_openapi_schema.py --update` and commit the result.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
