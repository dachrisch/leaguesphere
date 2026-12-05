#!/usr/bin/env python3
"""Presence gate for the frontend ESLint boundary rules.

ESLint enforces the rules; this stdlib check makes a silent removal fail CI.

Phase 5 (#2541): every listed app's flat config must contain
``no-restricted-imports`` with the test/testdata and cross-app patterns, and
``axios`` unless the app has a documented v1 override.

N4 gate G (#2729): the API-seam apps must also restrict runtime ``api/*``
imports inside ``src/components/**`` (``@typescript-eslint/no-restricted-imports``
with type imports allowed). Files that still import the API are listed per app
in ``<app>/eslint.api-imports.allowlist.txt``, which the config reads. The list
may only shrink: an entry whose file is gone or no longer imports ``api/*`` at
runtime fails, and so does an entry the base revision does not list.

N5 gate G8 (#2730): every TypeScript app must add ``noHandWrittenApiTypes()``
from ``packages/ls-client/eslint/apiTypes.mjs``, which rejects a hand-written
shape under a generated API type name.

Usage::

    python3 scripts/check_frontend_boundaries.py [--root .] [--base origin/master]

Regenerate the API-import allowlists from the current tree (to bootstrap them
or to drop entries; the base comparison rejects any entry added later)::

    python3 scripts/check_frontend_boundaries.py --generate
"""

from __future__ import annotations

import argparse
import pathlib
import re
import subprocess
import sys

# app directory -> whether the axios restriction is required
APPS = {
    "scorecard": False,  # v1 still imports axios directly until N4
    "scorecard_v2": True,
    "liveticker": True,
    "passcheck": True,
    "gameday_designer": True,
    "journey_dashboard": True,
    "help_chat": False,  # no HTTP client dependency; uses plain fetch
    "share": True,
    "packages/ls-client": True,
}
CONFIG = "eslint.config.mjs"
BASE_TOKENS = ("no-restricted-imports", "__tests__/**", "testdata/**", "src/**")

# N5 gate G8: TypeScript apps that must reject hand-written API types.
API_TYPE_APPS = {
    "scorecard_v2",
    "liveticker",
    "passcheck",
    "gameday_designer",
    "journey_dashboard",
    "share",
}
API_TYPE_TOKENS = ("packages/ls-client/eslint/apiTypes.mjs", "noHandWrittenApiTypes()")

# N4 gate G: apps whose components may not import src/api/* at runtime.
API_SEAM_APPS = ("gameday_designer", "scorecard_v2")
API_ALLOWLIST = "eslint.api-imports.allowlist.txt"
API_TOKENS = (
    "@typescript-eslint/no-restricted-imports",
    "src/components/**",
    "allowTypeImports: true",
    API_ALLOWLIST,
)
COMPONENTS = "src/components"
API_SOURCE = re.compile(r"^(\.\./)+api(/.*)?$")
STATEMENT = re.compile(
    r"^\s*(?:import|export)\b(?P<clause>[^;'\"]*?)\bfrom\s*['\"](?P<source>[^'\"]+)['\"]"
    r"|^\s*import\s*['\"](?P<bare>[^'\"]+)['\"]",
    re.MULTILINE,
)
API_HEADER = """\
# Components that still import src/api/* at runtime (N4 gate G, #2729).
#
# One path per line, relative to this app directory. ESLint turns
# @typescript-eslint/no-restricted-imports off for these files only; every
# other file under src/components/** is checked.
#
# The list may only shrink: scripts/check_frontend_boundaries.py fails an
# entry whose file is gone or no longer imports api/* at runtime, and an entry
# the base revision does not list.
#
# Regenerate: python3 scripts/check_frontend_boundaries.py --generate
"""


def git(root, *args):
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=False
    )


def is_type_only(clause):
    clause = clause.strip()
    if clause.startswith("type ") or clause.startswith("type{"):
        return True
    names = clause.strip("{} \n\t")
    if not clause.startswith("{") or not names:
        return False
    specifiers = [part.strip() for part in names.split(",") if part.strip()]
    return all(part.startswith("type ") for part in specifiers)


def imports_api_at_runtime(text):
    for match in STATEMENT.finditer(text):
        source = match.group("source") or match.group("bare")
        if not API_SOURCE.match(source):
            continue
        if match.group("bare") or not is_type_only(match.group("clause")):
            return True
    return False


def is_component_source(relative):
    p = pathlib.PurePosixPath(relative)
    if p.suffix not in {".ts", ".tsx"} or "__tests__" in p.parts:
        return False
    return not re.search(r"\.(test|spec)\.tsx?$", p.name)


def read_allowlist(text):
    entries = []
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            entries.append(line)
    return entries


def api_offenders(root, app):
    app_dir = pathlib.Path(root) / app
    found = []
    for path in sorted((app_dir / COMPONENTS).rglob("*")):
        relative = path.relative_to(app_dir).as_posix()
        if not path.is_file() or not is_component_source(relative):
            continue
        if imports_api_at_runtime(path.read_text(encoding="utf-8")):
            found.append(relative)
    return sorted(found)


def check_api_seam(root, app, base):
    problems = []
    config = pathlib.Path(root) / app / CONFIG
    text = config.read_text(encoding="utf-8") if config.is_file() else ""
    missing = [token for token in API_TOKENS if token not in text]
    if missing:
        problems.append(f"{app}: api seam rule missing {', '.join(missing)}")
    allowlist = pathlib.Path(root) / app / API_ALLOWLIST
    if not allowlist.is_file():
        return problems + [f"{app}: missing {API_ALLOWLIST}"]
    listed = read_allowlist(allowlist.read_text(encoding="utf-8"))
    for entry in listed:
        target = pathlib.Path(root) / app / entry
        if not target.is_file():
            problems.append(f"{app}/{entry}: listed in {API_ALLOWLIST} but gone")
        elif not imports_api_at_runtime(target.read_text(encoding="utf-8")):
            problems.append(
                f"{app}/{entry}: no longer imports api/*; delete it from "
                f"{API_ALLOWLIST}"
            )
    if base:
        previous = git(root, "show", f"{base}:{app}/{API_ALLOWLIST}")
        if previous.returncode == 0:
            known = set(read_allowlist(previous.stdout))
            for entry in listed:
                if entry not in known:
                    problems.append(
                        f"{app}/{entry}: added to {API_ALLOWLIST}; it may only shrink"
                    )
    return problems


def resolve_base(root, base):
    result = git(root, "merge-base", base, "HEAD")
    if result.returncode == 0 and result.stdout.strip():
        return result.stdout.strip()
    return base


def uncommented(text):
    """``text`` without its ``//`` comment lines (a commented-out call is gone)."""
    return "\n".join(
        line for line in text.splitlines() if not line.lstrip().startswith("//")
    )


def check(root, base=None):
    root = pathlib.Path(root)
    problems = []
    for app, needs_axios in APPS.items():
        config = root / app / CONFIG
        if not config.is_file():
            problems.append(f"{app}: missing {CONFIG}")
            continue
        text = config.read_text(encoding="utf-8")
        missing = [token for token in BASE_TOKENS if token not in text]
        if needs_axios and "axios" not in text:
            missing.append("axios")
        if app in API_TYPE_APPS:
            code = uncommented(text)
            missing += [token for token in API_TYPE_TOKENS if token not in code]
        if missing:
            problems.append(f"{app}: missing {', '.join(missing)}")
    merge_base = resolve_base(root, base) if base else None
    for app in API_SEAM_APPS:
        problems += check_api_seam(root, app, merge_base)
    return problems


def generate(root):
    for app in API_SEAM_APPS:
        found = api_offenders(root, app)
        body = API_HEADER + "".join(f"{entry}\n" for entry in found)
        target = pathlib.Path(root) / app / API_ALLOWLIST
        target.write_text(body, encoding="utf-8", newline="\n")
        print(
            f"frontend boundaries: wrote {len(found)} entries to {app}/{API_ALLOWLIST}"
        )
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument(
        "--base",
        default=None,
        help="compare the API-import allowlists with this revision (shrink-only)",
    )
    parser.add_argument(
        "--generate",
        action="store_true",
        help=f"rewrite every {API_ALLOWLIST} from the current tree",
    )
    args = parser.parse_args(argv)
    if args.generate:
        return generate(args.root)
    problems = check(args.root, args.base)
    if problems:
        for problem in problems:
            print(f"frontend boundaries: {problem}", file=sys.stderr)
        return 1
    print(
        f"frontend boundaries OK: {len(APPS)} apps, "
        f"api seam in {', '.join(API_SEAM_APPS)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
