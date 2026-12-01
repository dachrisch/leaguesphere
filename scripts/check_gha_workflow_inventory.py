#!/usr/bin/env python3
"""Guard the GitHub Actions workflow inventory (Phase 5, #2541).

Dead dispatch-only workflows must stay deleted, kept workflows must exist and
declare a trigger, and every in-repo ``uses: ./.github/workflows/X`` must
resolve to a tracked file. Stdlib only.

Usage::

    python3 scripts/check_gha_workflow_inventory.py [--root .]
"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys

WORKFLOWS = ".github/workflows"
DELETE = {
    "ci.yaml",
    "ci_pr.yaml",
}
KEEP = {
    "ci_branch.yaml",
    "deploy.yaml",
    "dco.yaml",
    "reuse.yaml",
    "release-please.yaml",
    "release-please-automerge.yaml",
    "release-please-finalize.yaml",
    "part_build_test.yaml",
    "part_node_test_matrix.yaml",
    "part_check_migrations.yaml",
    "part_docker_build.yaml",
    "part_docker_push_artifact.yaml",
    "part_docker_push_staging.yaml",
    "part_docker_test.yaml",
    "part_node_build.yaml",
    "part_run_migrations.yaml",
    "part_test_compose_network.yaml",
}
USES_RE = re.compile(r"uses:\s*\./\.github/workflows/([A-Za-z0-9._-]+)")


def workflow_dir(root):
    return pathlib.Path(root) / WORKFLOWS


def check(root):
    directory = workflow_dir(root)
    problems = []
    if not directory.is_dir():
        return [f"missing {WORKFLOWS}"]
    for name in sorted(DELETE):
        if (directory / name).is_file():
            problems.append(f"{name}: dead workflow is still present")
    for name in sorted(KEEP):
        path = directory / name
        if not path.is_file():
            problems.append(f"{name}: kept workflow is missing")
            continue
        if not re.search(r"^on:", path.read_text(encoding="utf-8"), re.M):
            problems.append(f"{name}: kept workflow has no trigger")
    for path in sorted(directory.glob("*.y*ml")):
        for target in USES_RE.findall(path.read_text(encoding="utf-8")):
            if not (directory / target).is_file():
                problems.append(f"{path.name}: uses missing workflow {target}")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    args = parser.parse_args(argv)
    problems = check(args.root)
    if problems:
        for problem in problems:
            print(f"GHA inventory: {problem}", file=sys.stderr)
        return 1
    print(f"GHA inventory OK: {len(KEEP)} kept, {len(DELETE)} removed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
