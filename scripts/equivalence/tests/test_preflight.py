"""Preflight must fail before a 20-minute run, on the things that waste it.

Each check below caught a real wasted run during the W1-W3 waves: a ref on a
different release (every HTML probe differs in the footer), a held run lock
(two overlapping runs), a dead side (TLS flake), or a candidate image whose
migrations are not applied (the schema check aborts the apply).
"""

from __future__ import annotations

from pathlib import Path
import sys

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
