"""Tests for scripts/verify_app.py (mocked run helper, 100 % branches)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "verify_app.py"


@pytest.fixture()
def module():
    spec = importlib.util.spec_from_file_location("verify_app", SCRIPT)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def make_app(tmp_path, name, scripts, coverage=True):
    directory = tmp_path / name
    directory.mkdir(parents=True)
    (directory / "package.json").write_text(
        json.dumps({"scripts": scripts}), encoding="utf-8"
    )
    if coverage:
        target = directory / "coverage"
        target.mkdir()
        (target / "coverage-final.json").write_text("{}", encoding="utf-8")
    return tmp_path


def set_fake_run(module, monkeypatch, calls, fail_on=None, write_coverage=True):
    def fake_run(command, cwd):
        calls.append((command, cwd))
        if fail_on and fail_on in " ".join(command):
            raise module.VerifyError(f"step failed: {' '.join(command)}")
        if write_coverage and "test:coverage" in command:
            target = Path(cwd) / "coverage"
            target.mkdir(exist_ok=True)
            (target / "coverage-final.json").write_text("{}", encoding="utf-8")

    monkeypatch.setattr(module, "run", fake_run)


def test_unknown_app_fails(module, tmp_path):
    with pytest.raises(module.VerifyError, match="unknown app"):
        module.verify("nope", "origin/master", tmp_path)


def test_missing_package_json_fails(module, tmp_path):
    with pytest.raises(module.VerifyError, match="missing package.json"):
        module.verify("scorecard-v2", "origin/master", tmp_path)


def test_success_runs_all_steps_and_gate(module, tmp_path, monkeypatch):
    root = make_app(
        tmp_path,
        "scorecard_v2",
        {"test:coverage": "x", "eslint": "x", "typecheck": "x", "build": "x"},
        coverage=False,
    )
    calls = []
    set_fake_run(module, monkeypatch, calls)
    module.verify("scorecard-v2", "origin/master", root)

    joined = [" ".join(command) for command, _ in calls]
    assert joined[0] == "npm run test:coverage"
    assert joined[1] == "npm run eslint"
    assert joined[2] == "npm run typecheck"
    assert joined[3] == "npm run build"
    assert "scripts/check_frontend_branch_coverage.py" in joined[4]
    assert "--shard scorecard-v2" in joined[4]


def test_absent_optional_scripts_are_skipped(module, tmp_path, monkeypatch):
    root = make_app(
        tmp_path, "scorecard_v2", {"test:coverage": "x", "eslint": "x"}, coverage=False
    )
    calls = []
    set_fake_run(module, monkeypatch, calls)
    module.verify("scorecard-v2", "origin/master", root)

    joined = [" ".join(command) for command, _ in calls]
    assert joined[0] == "npm run test:coverage"
    assert joined[1] == "npm run eslint"
    assert "check_frontend_branch_coverage.py" in joined[-1]
    assert not any("typecheck" in command for command in joined)


def test_failing_step_stops(module, tmp_path, monkeypatch):
    root = make_app(
        tmp_path, "scorecard_v2", {"test:coverage": "x", "eslint": "x"}, coverage=False
    )
    calls = []
    set_fake_run(module, monkeypatch, calls, fail_on="npm run eslint")
    with pytest.raises(module.VerifyError, match="step failed"):
        module.verify("scorecard-v2", "origin/master", root)


def test_missing_coverage_json_fails(module, tmp_path, monkeypatch):
    root = make_app(tmp_path, "scorecard_v2", {"test:coverage": "x"}, coverage=False)
    calls = []
    set_fake_run(module, monkeypatch, calls, write_coverage=False)
    with pytest.raises(module.VerifyError, match="did not emit"):
        module.verify("scorecard-v2", "origin/master", root)


def test_package_only_skips_gate(module, tmp_path, monkeypatch):
    root = make_app(
        tmp_path,
        "packages/ls-client",
        {"test:coverage": "x", "eslint": "x", "typecheck": "x"},
        coverage=False,
    )
    calls = []
    set_fake_run(module, monkeypatch, calls)
    module.verify("ls-client", "origin/master", root)

    joined = [" ".join(command) for command, _ in calls]
    assert joined == ["npm run test:coverage", "npm run eslint", "npm run typecheck"]


def test_main_reports_failure(module, capsys):
    assert module.main(["--app", "scorecard-v2", "--root", "/nonexistent"]) == 1
    assert "verify FAILED" in capsys.readouterr().err


def test_main_success(module, tmp_path, monkeypatch, capsys):
    root = make_app(tmp_path, "share", {"test:coverage": "x", "eslint": "x"})
    calls = []
    set_fake_run(module, monkeypatch, calls)
    assert module.main(["--app", "share", "--root", str(root), "--base", "main"]) == 0
    assert "verify OK" in capsys.readouterr().out


def test_run_success(module, monkeypatch):
    class Result:
        returncode = 0

    monkeypatch.setattr(
        module.subprocess, "run", lambda *a, **k: Result(), raising=False
    )
    module.run(["npm", "run", "x"], ".")


def test_run_failure(module, monkeypatch):
    class Result:
        returncode = 2

    monkeypatch.setattr(
        module.subprocess, "run", lambda *a, **k: Result(), raising=False
    )
    with pytest.raises(module.VerifyError, match="step failed"):
        module.run(["npm", "run", "x"], ".")
