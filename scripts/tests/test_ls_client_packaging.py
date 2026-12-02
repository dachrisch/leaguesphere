"""Packaging smoke test for the shared frontend client (Phase 4, Layer 1).

Stdlib-only and deliberately independent of the Django test database so it can
run anywhere. It fails closed when the `file:` plumbing is incomplete:

- packages/ls-client exists with a consumable manifest;
- every app that declares the dependency uses exactly `file:../packages/ls-client`;
- the frontend Docker image copies the package into the build stage;
- both GHA npm cache keys include the package manifest;
- CircleCI scope rules route a package-only change to all seven frontend jobs
  plus the image build.
"""

from __future__ import annotations

import json
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PACKAGE = os.path.join(ROOT, "packages", "ls-client")
APPS = (
    "share",
    "journey_dashboard",
    "passcheck",
    "gameday_designer",
    "liveticker",
    "scorecard",
    "scorecard_v2",
)
FRONTEND_JOBS = (
    "run-share",
    "run-journey",
    "run-passcheck",
    "run-designer",
    "run-liveticker",
    "run-scorecard",
    "run-scorecard-v2",
    "run-images",
)
DEPENDENCY = "file:../packages/ls-client"


def _read(path: str) -> str:
    with open(os.path.join(ROOT, path), encoding="utf-8") as handle:
        return handle.read()


def test_package_manifest_is_consumable():
    manifest_path = os.path.join(PACKAGE, "package.json")
    assert os.path.isfile(manifest_path), "packages/ls-client/package.json is missing"
    with open(manifest_path, encoding="utf-8") as handle:
        manifest = json.load(handle)
    assert manifest.get("name") == "ls-client"
    assert manifest.get("type") == "module"
    assert "exports" in manifest or "main" in manifest
    for script in ("test:run", "test:coverage", "typecheck", "eslint"):
        assert script in manifest.get("scripts", {}), f"missing script {script}"
    assert "workspaces" not in manifest


def test_consumers_use_the_exact_file_dependency():
    consumers = []
    for app in APPS:
        path = os.path.join(ROOT, app, "package.json")
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as handle:
            manifest = json.load(handle)
        version = manifest.get("dependencies", {}).get("ls-client")
        if version is not None:
            consumers.append(app)
            assert version == DEPENDENCY, f"{app} uses {version!r}"
    assert consumers, "no app declares the ls-client dependency"


def test_dockerfile_copies_the_package():
    dockerfile = _read(os.path.join("container", "nginx.Dockerfile"))
    assert re.search(
        r"^COPY packages/ls-client /packages/ls-client\s*$", dockerfile, re.M
    ), "node-builder stage does not copy packages/ls-client"


def test_gha_cache_keys_include_the_package_manifest():
    # Phase 5 Layer 9 deleted the caller-less part_node_build workflow; the
    # remaining node matrix is the one that caches the shared package.
    workflow = ".github/workflows/part_node_test_matrix.yaml"
    text = _read(workflow)
    for manifest in (
        "packages/ls-client/package.json",
        "packages/ls-client/package-lock.json",
    ):
        assert manifest in text, f"{workflow} npm cache key ignores {manifest}"


def test_scope_rules_cover_all_frontend_jobs():
    mapping = _read(os.path.join(".circleci", "scope-mapping.txt"))
    lines = [
        line.strip()
        for line in mapping.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    for job in FRONTEND_JOBS:
        assert any(
            re.match(r"packages/ls-client/\.\*", line)
            and re.search(rf"\s{re.escape(job)}\s", line)
            for line in lines
        ), f"scope mapping is missing packages/ls-client -> {job}"


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except AssertionError as exc:
                failures += 1
                print(f"FAIL {name}: {exc}")
    raise SystemExit(1 if failures else 0)
