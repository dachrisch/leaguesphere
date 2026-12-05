"""Tests for scripts/check_frontend_boundaries.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_frontend_boundaries.py"
REPO = Path(__file__).resolve().parents[2]


@pytest.fixture()
def gate():
    spec = importlib.util.spec_from_file_location("check_frontend_boundaries", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_config(root, app, body):
    directory = root / app
    directory.mkdir(parents=True)
    (directory / "eslint.config.mjs").write_text(body, encoding="utf-8")


def test_real_tree_passes(gate):
    assert gate.check(str(REPO)) == []


def test_missing_config_fails(gate, tmp_path):
    problems = gate.check(str(tmp_path))
    assert problems
    assert "missing eslint.config.mjs" in problems[0]


def test_missing_rule_block_fails(gate, tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "APPS", {"share": True})
    write_config(tmp_path, "share", "export default [];\n")
    assert any("no-restricted-imports" in p for p in gate.check(str(tmp_path)))


def test_missing_axios_fails(gate, tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "APPS", {"share": True})
    write_config(
        tmp_path,
        "share",
        "no-restricted-imports __tests__/** testdata/** src/**",
    )
    assert any("axios" in p for p in gate.check(str(tmp_path)))


def test_missing_api_type_rule_fails(gate, tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "APPS", {"share": True})
    monkeypatch.setattr(gate, "API_SEAM_APPS", ())
    write_config(
        tmp_path,
        "share",
        "no-restricted-imports __tests__/** testdata/** src/** axios",
    )
    problems = gate.check(str(tmp_path))
    assert problems == [
        "share: missing packages/ls-client/eslint/apiTypes.mjs,"
        " noHandWrittenApiTypes()"
    ]


def test_commented_out_api_type_rule_fails(gate, tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "APPS", {"share": True})
    monkeypatch.setattr(gate, "API_SEAM_APPS", ())
    write_config(
        tmp_path,
        "share",
        "no-restricted-imports __tests__/** testdata/** src/** axios\n"
        "import { x } from '../packages/ls-client/eslint/apiTypes.mjs';\n"
        "  // noHandWrittenApiTypes(),\n",
    )
    problems = gate.check(str(tmp_path))
    assert problems == ["share: missing noHandWrittenApiTypes()"]


def test_api_type_rule_present_passes(gate, tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "APPS", {"share": True})
    monkeypatch.setattr(gate, "API_SEAM_APPS", ())
    write_config(
        tmp_path,
        "share",
        "no-restricted-imports __tests__/** testdata/** src/** axios"
        " '../packages/ls-client/eslint/apiTypes.mjs' noHandWrittenApiTypes()",
    )
    assert gate.check(str(tmp_path)) == []


def test_scorecard_axios_override_passes(gate, tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "APPS", {"scorecard": False})
    monkeypatch.setattr(gate, "API_SEAM_APPS", ())
    write_config(
        tmp_path,
        "scorecard",
        "no-restricted-imports __tests__/** testdata/** src/**",
    )
    assert gate.check(str(tmp_path)) == []


def test_main_reports_failure(gate, capsys, monkeypatch):
    monkeypatch.setattr(gate, "APPS", {"share": True})
    assert gate.main(["--root", "/nonexistent"]) == 1
    assert "frontend boundaries" in capsys.readouterr().err


def test_main_success_real_tree(gate, capsys):
    assert gate.main(["--root", str(REPO)]) == 0
    assert "frontend boundaries OK" in capsys.readouterr().out


# --- N4 gate G: the api/* seam in src/components/** ---------------------------

SEAM_CONFIG = (
    "'@typescript-eslint/no-restricted-imports' src/components/** "
    "allowTypeImports: true eslint.api-imports.allowlist.txt"
)


class Result:
    def __init__(self, stdout="", returncode=0):
        self.stdout = stdout
        self.returncode = returncode


def seam_app(tmp_path, monkeypatch, gate, files, listed=(), config=SEAM_CONFIG):
    monkeypatch.setattr(gate, "APPS", {})
    monkeypatch.setattr(gate, "API_SEAM_APPS", ("app",))
    write_config(tmp_path, "app", config)
    for name, text in files.items():
        target = tmp_path / "app" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    if listed is not None:
        body = "# header\n\n" + "".join(f"{entry}\n" for entry in listed)
        (tmp_path / "app" / gate.API_ALLOWLIST).write_text(body, encoding="utf-8")


def fake_base(gate, monkeypatch, allowlist=None, merge_base=True):
    def run(root, *args):
        if args[0] == "merge-base":
            return Result("sha\n" if merge_base else "", 0 if merge_base else 1)
        if allowlist is None:
            return Result("", 128)
        return Result(allowlist)

    monkeypatch.setattr(gate, "git", run)


@pytest.mark.parametrize(
    "text, runtime",
    [
        ("import { api } from '../api/designerApi';", True),
        ('import api, { type X } from "../../api";', True),
        ("export * from '../api/x';", True),
        ("import '../api/sideEffect';", True),
        ("import {\n  a,\n  b,\n} from '../../../api/x';", True),
        ("import type { X } from '../api/types';", False),
        ("import { type X, type Y } from '../api/types';", False),
        ("import type{X} from '../api/types';", False),
        ("import {} from '../api/types';", True),
        ("import { x } from '../hooks/api/useX';", False),
        ("import { x } from './api';", False),
        ("import { x } from 'axios';", False),
    ],
)
def test_imports_api_at_runtime(gate, text, runtime):
    assert gate.imports_api_at_runtime(text) is runtime


def test_seam_offenders_listed_pass(gate, tmp_path, monkeypatch):
    seam_app(
        tmp_path,
        monkeypatch,
        gate,
        {
            "src/components/A.tsx": "import { api } from '../api/x';",
            "src/components/B.tsx": "import type { T } from '../api/types';",
        },
        listed=["src/components/A.tsx"],
    )
    fake_base(gate, monkeypatch, allowlist="src/components/A.tsx\n")
    assert gate.check(str(tmp_path), "origin/master") == []


def test_seam_rule_or_allowlist_missing_fails(gate, tmp_path, monkeypatch):
    seam_app(tmp_path, monkeypatch, gate, {}, listed=None, config="export default [];")
    assert gate.check(str(tmp_path)) == [
        "app: api seam rule missing @typescript-eslint/no-restricted-imports, "
        "src/components/**, allowTypeImports: true, "
        "eslint.api-imports.allowlist.txt",
        "app: missing eslint.api-imports.allowlist.txt",
    ]


def test_seam_missing_config_fails(gate, tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "APPS", {})
    monkeypatch.setattr(gate, "API_SEAM_APPS", ("app",))
    problems = gate.check(str(tmp_path))
    assert problems[0].startswith("app: api seam rule missing")


def test_seam_stale_entries_fail(gate, tmp_path, monkeypatch):
    seam_app(
        tmp_path,
        monkeypatch,
        gate,
        {"src/components/Clean.tsx": "import { useX } from '../hooks/api/useX';"},
        listed=["src/components/Clean.tsx", "src/components/Gone.tsx"],
    )
    assert gate.check(str(tmp_path)) == [
        "app/src/components/Clean.tsx: no longer imports api/*; delete it from "
        "eslint.api-imports.allowlist.txt",
        "app/src/components/Gone.tsx: listed in eslint.api-imports.allowlist.txt "
        "but gone",
    ]


def test_seam_added_entry_fails(gate, tmp_path, monkeypatch):
    seam_app(
        tmp_path,
        monkeypatch,
        gate,
        {
            "src/components/A.tsx": "import { api } from '../api/x';",
            "src/components/B.tsx": "import { api } from '../api/x';",
        },
        listed=["src/components/A.tsx", "src/components/B.tsx"],
    )
    fake_base(gate, monkeypatch, allowlist="src/components/A.tsx\n", merge_base=False)
    assert gate.check(str(tmp_path), "origin/master") == [
        "app/src/components/B.tsx: added to eslint.api-imports.allowlist.txt; "
        "it may only shrink"
    ]


def test_seam_without_base_allowlist_is_bootstrap(gate, tmp_path, monkeypatch):
    seam_app(
        tmp_path,
        monkeypatch,
        gate,
        {"src/components/A.tsx": "import { api } from '../api/x';"},
        listed=["src/components/A.tsx"],
    )
    fake_base(gate, monkeypatch, allowlist=None)
    assert gate.check(str(tmp_path), "origin/master") == []


def test_generate_lists_runtime_importers_only(gate, tmp_path, monkeypatch, capsys):
    seam_app(
        tmp_path,
        monkeypatch,
        gate,
        {
            "src/components/b/Z.tsx": "import { api } from '../../api/x';",
            "src/components/A.ts": "export { api } from '../api/x';",
            "src/components/Types.tsx": "import type { T } from '../api/types';",
            "src/components/A.test.tsx": "import { api } from '../api/x';",
            "src/components/__tests__/B.tsx": "import { api } from '../../api/x';",
            "src/components/readme.md": "import { api } from '../api/x';",
        },
        listed=None,
    )
    assert gate.main(["--root", str(tmp_path), "--generate"]) == 0
    text = (tmp_path / "app" / gate.API_ALLOWLIST).read_text(encoding="utf-8")
    assert text.startswith(gate.API_HEADER)
    assert gate.read_allowlist(text) == [
        "src/components/A.ts",
        "src/components/b/Z.tsx",
    ]
    assert "wrote 2 entries" in capsys.readouterr().out


def test_real_allowlists_match_the_tree(gate):
    for app in gate.API_SEAM_APPS:
        listed = gate.read_allowlist(
            (REPO / app / gate.API_ALLOWLIST).read_text(encoding="utf-8")
        )
        assert listed == gate.api_offenders(REPO, app)


def test_git_runs_without_raising(gate):
    assert gate.git(str(REPO), "--version").returncode == 0
