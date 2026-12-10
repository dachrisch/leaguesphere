"""Guard: the GHA Python job must not collect both equivalence suites at once.

`scripts/equivalence/tests/` and `scripts/equivalence/frontend/tests/` have no
`__init__.py` package chain, and both ship a `test_runner.py` plus a `runner`
module that the tests import by bare name. Under pytest's default `prepend`
import mode a test module is registered in `sys.modules` by its bare basename,
so a single session that collects both trees cannot import the second one:

    import file mismatch:
    imported module 'test_runner' has this __file__ attribute:
      .../scripts/equivalence/frontend/tests/test_runner.py
    which is not the same as the test file we want to collect:
      .../scripts/equivalence/tests/test_runner.py

CircleCI never hit this: each shard runs explicit paths and the journey harness
gets its own `--confcutdir=scripts/equivalence/frontend/tests` session
(`.circleci/continue.yml`, `python-cross`). The GitHub Actions port ran one bare
`uv run pytest` over the whole repo, which kept `master` red from 2026-11-28
(run 46155347427 on 8611fa69) onwards with five collection errors.

The invariants pinned here:

- every pytest invocation in the GHA Python job either scopes the harness out
  with ``--ignore=scripts/equivalence/frontend`` or targets the harness tests
  explicitly;
- the repository-wide invocation also scopes out the deploy bundle
  (``--ignore=container/ansible``), whose tests need an Ansible checkout;
- the harness invocation keeps ``--confcutdir``, so the repository-root
  conftest does not leak into that session;
- at least one invocation targets the harness explicitly, so "ignore it
  everywhere" cannot silently drop the harness suite.
"""

from __future__ import annotations

import os

WORKFLOW = os.path.join(
    os.path.dirname(__file__),
    "..",
    "..",
    ".github",
    "workflows",
    "part_build_test.yaml",
)
HARNESS_DIR = "scripts/equivalence/frontend"
HARNESS_TESTS = "scripts/equivalence/frontend/tests"
DEPLOY_BUNDLE_DIR = "container/ansible"


def workflow_text() -> str:
    with open(WORKFLOW, encoding="utf-8") as handle:
        return handle.read()


def pytest_invocations() -> list[str]:
    """Every shell command line in the workflow that invokes pytest."""
    return [
        line.strip()
        for line in workflow_text().splitlines()
        if "pytest" in line and not line.strip().startswith("#")
    ]


def test_workflow_runs_pytest_at_all():
    assert pytest_invocations(), f"no pytest invocation found in {WORKFLOW}"


def test_no_invocation_collects_both_equivalence_suites():
    for command in pytest_invocations():
        if HARNESS_TESTS in command:
            continue
        assert f"--ignore={HARNESS_DIR}" in command, (
            "a pytest run that does not target the frontend journey harness must "
            f"pass --ignore={HARNESS_DIR}, otherwise the two test_runner.py "
            f"modules collide on import: {command}"
        )


def test_repo_wide_invocation_ignores_the_deploy_bundle():
    for command in pytest_invocations():
        if HARNESS_TESTS in command:
            continue
        assert f"--ignore={DEPLOY_BUNDLE_DIR}" in command, (
            "the repository-wide pytest run must pass "
            f"--ignore={DEPLOY_BUNDLE_DIR}, otherwise it collects the Ansible "
            f"tests that need an infra/Ansible checkout: {command}"
        )


def test_harness_invocation_keeps_its_own_confcutdir():
    harness_runs = [c for c in pytest_invocations() if HARNESS_TESTS in c]
    assert harness_runs, (
        "the frontend journey harness must keep its own pytest invocation "
        f"({HARNESS_TESTS}); it cannot run in the shared session"
    )
    for command in harness_runs:
        assert f"--confcutdir={HARNESS_TESTS}" in command, (
            "the harness session must keep --confcutdir so the root conftest "
            f"does not leak into it: {command}"
        )
