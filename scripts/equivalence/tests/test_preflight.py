"""Preflight must fail before a 20-minute run, on the things that waste it.

Each check below caught a real wasted run during the W1-W3 waves: a ref on a
different release (every HTML probe differs in the footer), a held run lock
(two overlapping runs), a dead side (TLS flake), or a candidate image whose
migrations are not applied (the schema check aborts the apply).
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import preflight  # noqa: E402


def test_version_from_login_page():
    html = (
        '<a href="https://github.com/dachrisch/leaguesphere/releases/tag/v6.10.0"'
        ' target="_blank" rel="noopener"\n'
        '   class="text-muted text-decoration-none">v6.10.0</a>'
    )
    assert preflight.version_from_login_page(html) == "6.10.0"


def test_version_from_login_page_without_a_footer():
    assert preflight.version_from_login_page("<html>login</html>") is None


def test_compare_versions_reports_a_release_mismatch():
    problem = preflight.compare_versions("6.9.17", "6.10.0")
    assert problem and "6.9.17" in problem and "6.10.0" in problem


def test_compare_versions_accepts_equal_or_unknown():
    assert preflight.compare_versions("6.10.0", "6.10.0") is None
    assert preflight.compare_versions(None, "6.10.0") is None


def test_compare_shas():
    assert preflight.compare_sha("ref", "abc123", "abc123") is None
    problem = preflight.compare_sha("cand", "def456", "abc123")
    assert problem and "def456" in problem and "abc123" in problem
    assert preflight.compare_sha("cand", "def456", None) is None


class FakeResponse:
    def __init__(self, status=200, body="", data=None):
        self.status = status
        self.body = body
        self._data = data

    def json(self):
        if self._data is None:
            raise ValueError("no JSON body")
        return self._data


class FakeSession:
    """A session whose answer depends on the side it talks to."""

    sides = {}

    def __init__(self, base, username="", password=""):
        self.base = base

    def request(self, path):
        side = FakeSession.sides[self.base]
        if side.get("dead"):
            raise OSError(f"{self.base} is gone")
        if path == "/health/version/":
            return FakeResponse(200, data={"sha": side["sha"]})
        if path == "/login/":
            return FakeResponse(200, body=side["login"])
        raise AssertionError(f"unexpected path {path}")


def use_fake_sides(monkeypatch):
    sides = {}
    monkeypatch.setattr(preflight.transport, "Session", FakeSession)
    monkeypatch.setattr(FakeSession, "sides", sides)
    return sides


def add_side(sides, base, sha="abc123def", version="6.10.0", dead=False):
    login = "<html>login</html>"
    if version is not None:
        login = f'<a href="https://github.com/x/releases/tag/v{version}">v{version}</a>'
    sides[base] = {"sha": sha, "login": login, "dead": dead}
    return base


def test_side_sha_reads_the_health_endpoint():
    class Session:
        def request(self, path):
            assert path == "/health/version/"
            return FakeResponse(200, data={"sha": "abc123"})

    assert preflight.side_sha(Session()) == "abc123"


def test_side_sha_raises_when_health_is_not_ok():
    class Session:
        def request(self, path):
            return FakeResponse(503)

    with pytest.raises(RuntimeError, match="503"):
        preflight.side_sha(Session())


def test_migrations_problem_reports_unapplied_migrations(monkeypatch):
    monkeypatch.setattr(
        preflight.subprocess, "run", lambda *a, **k: type("R", (), {"returncode": 1})()
    )

    problem = preflight.migrations_problem("ls_agent.cand")

    assert problem and "unapplied migrations" in problem


def test_migrations_problem_accepts_applied_migrations(monkeypatch):
    monkeypatch.setattr(
        preflight.subprocess, "run", lambda *a, **k: type("R", (), {"returncode": 0})()
    )

    assert preflight.migrations_problem("ls_agent.cand") is None


def test_main_passes_when_both_sides_agree(monkeypatch, tmp_path, capsys):
    sides = use_fake_sides(monkeypatch)
    ref = add_side(sides, "http://ref")
    cand = add_side(sides, "http://cand")

    code = preflight.main(
        ["--ref", ref, "--cand", cand, "--lock-file", str(tmp_path / "run.lock")]
    )

    assert code == 0
    assert "PREFLIGHT OK" in capsys.readouterr().out


def test_main_reports_expected_sha_mismatches(monkeypatch, tmp_path, capsys):
    sides = use_fake_sides(monkeypatch)
    ref = add_side(sides, "http://ref", sha="aaaa1111")
    cand = add_side(sides, "http://cand", sha="bbbb2222")

    code = preflight.main(
        [
            "--ref",
            ref,
            "--cand",
            cand,
            "--expect-ref-sha",
            "cccc3333",
            "--expect-cand-sha",
            "dddd4444",
            "--lock-file",
            str(tmp_path / "run.lock"),
        ]
    )

    out = capsys.readouterr().out
    assert code == 1
    assert "aaaa1111" in out and "bbbb2222" in out


def test_main_reports_a_release_mismatch(monkeypatch, tmp_path, capsys):
    sides = use_fake_sides(monkeypatch)
    ref = add_side(sides, "http://ref", version="6.10.0")
    cand = add_side(sides, "http://cand", version="6.10.1")

    code = preflight.main(
        ["--ref", ref, "--cand", cand, "--lock-file", str(tmp_path / "run.lock")]
    )

    assert code == 1
    assert "every HTML probe will differ" in capsys.readouterr().out


def test_main_reports_both_dead_sides(monkeypatch, tmp_path, capsys):
    sides = use_fake_sides(monkeypatch)
    ref = add_side(sides, "http://ref", dead=True)
    cand = add_side(sides, "http://cand", dead=True)

    code = preflight.main(
        ["--ref", ref, "--cand", cand, "--lock-file", str(tmp_path / "run.lock")]
    )

    out = capsys.readouterr().out
    assert code == 1
    assert "ref (http://ref) is not answering" in out
    assert "cand (http://cand) is not answering" in out


def test_main_reports_a_held_lock(monkeypatch, tmp_path, capsys):
    sides = use_fake_sides(monkeypatch)
    ref = add_side(sides, "http://ref")
    cand = add_side(sides, "http://cand")
    monkeypatch.setattr(preflight.runner, "acquire_lock", lambda path: None)
    monkeypatch.setattr(
        preflight.runner, "lock_holder", lambda path: "4242 2026-12-10T00:00:00"
    )

    code = preflight.main(["--ref", ref, "--cand", cand, "--lock-file", "held"])

    out = capsys.readouterr().out
    assert code == 1
    assert "another run holds held" in out
    assert "4242" in out


def test_main_reports_unapplied_migrations(monkeypatch, tmp_path, capsys):
    sides = use_fake_sides(monkeypatch)
    ref = add_side(sides, "http://ref")
    cand = add_side(sides, "http://cand")
    seen = []

    def fake_problem(container):
        seen.append(container)
        return "boom" if container == "bad" else None

    monkeypatch.setattr(preflight, "migrations_problem", fake_problem)

    code = preflight.main(
        [
            "--ref",
            ref,
            "--cand",
            cand,
            "--migrate-container",
            "bad",
            "--migrate-container",
            "good",
            "--lock-file",
            str(tmp_path / "run.lock"),
        ]
    )

    out = capsys.readouterr().out
    assert code == 1
    assert seen == ["bad", "good"]
    assert "boom" in out
