"""Pages that extend base.html already have the site header.

A React app mounted inside such a page must not render its own LeagueSphere
brand bar: the visitor would see two app bars. Standalone shells (passcheck,
scorecard, scorecard_v2) bring their own bar and are not listed here.
"""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SOURCE_SUFFIXES = {".ts", ".tsx", ".js", ".jsx"}

EMBEDDED_APPS = [
    (
        "gameday_designer/templates/gameday_designer/index.html",
        "gameday_designer/src",
    ),
    ("journey/templates/journey_dashboard/index.html", "journey_dashboard/src"),
    ("liveticker/templates/liveticker/v2.html", "liveticker/src/v2"),
    ("share/templates/share/generator.html", "share/src"),
]


@pytest.mark.parametrize(("template", "source"), EMBEDDED_APPS)
def test_embedded_app_does_not_bring_a_second_brand_bar(template, source):
    assert '{% extends "base.html" %}' in (ROOT / template).read_text()

    files = [
        path
        for path in (ROOT / source).rglob("*")
        if path.suffix in SOURCE_SUFFIXES and "__tests__" not in path.parts
    ]
    assert files, f"no sources found under {source}"
    branded = [
        str(path.relative_to(ROOT))
        for path in files
        if "league_manager/brand/" in path.read_text()
    ]
    assert branded == []
