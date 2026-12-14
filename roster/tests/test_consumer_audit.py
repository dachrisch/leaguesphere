"""Phase R3 consumer audit: nobody outside passcheck reads its frozen roster tables.

Since the R2 cutover roster owns the roster tables and passcheck's copies are a
**frozen rollback snapshot**. A consumer that still reads them serves the
pre-cutover roster: the league office's pass-number fix would land in a table
verification no longer reads, a transfer would seed roles from rows roster does
not know, and an identity audit would match people who are not on the roster.

The check is source-level on purpose -- it catches an import, an
``apps.get_model("passcheck", "<model>")`` and a ``"passcheck.<model>"`` string
reference alike, including the dynamic forms ``lint-imports`` cannot see. The
one allowed file is the league export's exclusion map, which has to *name* every
model it leaves out.
"""

import ast
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

ROSTER_MODELS = {
    "Player",
    "Playerlist",
    "PlayerlistGameday",
    "PlayerlistTransfer",
    "PlayerHistoryEntry",
}

#: file -> why it may still name passcheck's roster models.
ALLOWED = {
    "access/service/export_league.py": (
        "the league export lists the frozen copies as not exported, so it has to"
        " name them until Phase C drops them"
    ),
}

SKIP_DIRS = {
    ".git",
    ".local",
    ".claude",
    ".opencode",
    ".venv",
    "venv",
    "node_modules",
    "site-packages",
    "__pycache__",
    "static",
    "migrations",
    "tests",
}

#: The two apps that legitimately touch passcheck's roster models.
SKIP_APPS = {"passcheck", "roster"}


def _is_skipped(path: Path, root: Path) -> bool:
    parts = path.relative_to(root).parts
    if parts[0] in SKIP_APPS:
        return True
    return any(part in SKIP_DIRS for part in parts[:-1])


def _findings(path: Path, tree: ast.AST) -> list[str]:
    """The lines of ``path`` that reference a frozen roster model."""
    found = []

    def add(node, what):
        found.append(f"{path}:{node.lineno}: {what}")

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "passcheck.models":
            names = {alias.name for alias in node.names}
            if names & ROSTER_MODELS:
                add(node, f"imports {sorted(names & ROSTER_MODELS)}")
        elif isinstance(node, ast.ImportFrom) and node.module == "passcheck":
            names = {alias.name for alias in node.names}
            if names & ROSTER_MODELS:
                add(node, f"imports {sorted(names & ROSTER_MODELS)}")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "passcheck.models":
                    add(node, "imports passcheck.models")
        elif isinstance(node, ast.Call):
            func = node.func
            name = getattr(func, "attr", getattr(func, "id", ""))
            if name != "get_model" or len(node.args) < 2:
                continue
            app, model = node.args[0], node.args[1]
            if (
                isinstance(app, ast.Constant)
                and app.value == "passcheck"
                and isinstance(model, ast.Constant)
                and model.value in ROSTER_MODELS
            ):
                add(node, f'get_model("passcheck", "{model.value}")')
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            app, _, model = node.value.partition(".")
            if app == "passcheck" and model in ROSTER_MODELS:
                add(node, f'references "{node.value}"')

    return found


def audit(root: Path, allowed: dict[str, str] | None = ALLOWED) -> list[str]:
    """Every source line outside passcheck that reads its frozen roster tables."""
    allowed = allowed or {}
    findings = []
    for path in sorted(root.rglob("*.py")):
        if _is_skipped(path, root):
            continue
        label = path.relative_to(root).as_posix()
        if label in allowed:
            continue
        findings.extend(_findings(label, ast.parse(path.read_text("utf-8"))))
    return findings


class ConsumerAuditTest(SimpleTestCase):
    def test_nothing_outside_passcheck_reads_the_frozen_roster_tables(self):
        assert audit(Path(settings.BASE_DIR)) == []

    def test_the_audit_sees_the_league_export_map(self):
        # the guard would be worthless if the walk silently found nothing
        findings = audit(Path(settings.BASE_DIR), allowed={})
        assert any("access/service/export_league.py" in finding for finding in findings)

    def test_the_audit_flags_every_reference_form(self):
        source = (
            "from passcheck.models import Playerlist\n"
            "from django.apps import apps\n"
            "apps.get_model('passcheck', 'PlayerlistTransfer')\n"
            "MODEL = 'passcheck.Player'\n"
        )
        found = _findings("sample.py", ast.parse(source))
        assert found == [
            "sample.py:1: imports ['Playerlist']",
            'sample.py:3: get_model("passcheck", "PlayerlistTransfer")',
            'sample.py:4: references "passcheck.Player"',
        ]
