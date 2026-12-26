"""Scorecard v2 renders the site's app bar with the shared stylesheet.

The markup exists twice (``site_header.html`` and React), the look only once in
``league_manager/css/site_header.css``. These checks fail when one side renames
or drops something the other still uses.
"""

import re
from pathlib import Path

from django.contrib.staticfiles import finders

APP = Path(__file__).resolve().parents[1]
STYLESHEET = "league_manager/css/site_header.css"
COMPONENTS = ("AppHeader.tsx", "AllAreas.tsx", "AccountMenu.tsx", "UserAvatar.tsx")
SHARED_CLASS = r"(?<![\w-])ls-[a-z]+(?:[-_a-z]*[a-z])?"


def _stylesheet():
    return Path(finders.find(STYLESHEET)).read_text()


def _component_classes():
    classes = set()
    for name in COMPONENTS:
        source = (APP / "src" / "components" / name).read_text()
        for value in re.findall(r"className=(?:\"[^\"]*\"|\{[^}]*\})", source):
            classes.update(re.findall(SHARED_CLASS, value))
    return classes


def test_every_shared_class_exists_in_the_stylesheet():
    used = _component_classes()
    assert {"ls-bar", "ls-panel", "ls-sheet", "ls-account", "ls-avatar"} <= used

    css = _stylesheet()
    # A column hook without rules of its own on the site either.
    defined = set(re.findall(r"\." + SHARED_CLASS[len(r"(?<![\w-])") :], css))
    missing = {name for name in used if f".{name}" not in defined}
    assert missing <= {"ls-panel__col"}, missing


def test_the_menus_take_their_colours_from_the_theme():
    """Every menu variable of the stylesheet is mapped to a scorecard token."""
    css = _stylesheet()
    variables = set(re.findall(r"var\((--ls-menu-[a-z]+)", css))
    assert variables == {
        "--ls-menu-bg",
        "--ls-menu-fg",
        "--ls-menu-muted",
        "--ls-menu-line",
        "--ls-menu-hover",
    }
    app_css = (APP / "src" / "styles" / "app.css").read_text()
    for variable in variables:
        assert re.search(rf"{variable}: var\(--[a-z-]+\);", app_css), variable

    # A fixed colour in a menu rule would ignore the theme.
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if not re.search(
            r"\.ls-(panel|account)(?![\w-]*__(count|heading i))", selector
        ):
            continue
        for declaration in re.findall(r"(?:^|\s)(?:background|color): ([^;]+);", body):
            assert "--ls-menu-" in declaration or not re.search(
                r"#fff|--ls-(navy|cream)", declaration
            ), (selector.strip(), declaration)


def test_both_shells_link_the_stylesheet_before_the_app_styles():
    for shell in (
        APP / "templates/scorecard_v2/index.html",
        APP / "static/scorecard_v2/app-shell.html",
    ):
        html = shell.read_text()
        assert html.index(STYLESHEET) < html.index("scorecard_v2.css"), shell.name
