"""Phase C contract: passcheck no longer has roster tables, and nothing names them.

Since the R2 cutover roster owns the roster tables; Phase C dropped passcheck's
frozen copies. This is the guard that keeps them gone: the four models must not
resolve, and no production module may import or name them (an import, an
``apps.get_model("passcheck", ...)`` call or a ``"passcheck.<model>"`` string) --
the dynamic forms ``lint-imports`` cannot see.

The scanner deliberately skips ``passcheck/`` and ``roster/``: passcheck may
still mention the former tables in its historical migrations, and roster's own
tests may quote a model name in a fixture. Everything else is a finding.
"""

import ast
from pathlib import Path

from django.apps import apps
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
#: file -> why it may name a former passcheck roster model. Empty since Phase C.
ALLOWED: dict[str, str] = {}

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


class ContractTest(SimpleTestCase):
    def test_the_frozen_models_are_gone(self):
        """A resurrected model would bring its table and a second source of truth."""
        for name in sorted(ROSTER_MODELS):
            with self.assertRaises(LookupError, msg=name):
                apps.get_model("passcheck", name)

    def test_nothing_names_a_frozen_roster_model(self):
        assert audit(Path(settings.BASE_DIR)) == []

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
