"""Nothing in the designer covers anything else (bug 17 of #3423)."""

import os

os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")

import pytest
from django.contrib.auth.models import User
from playwright.sync_api import Page, expect

from gamedays.models import Gameday, GamedayDesignerState, League, Season

SCREENSHOT_DIR = "test-reports/layout-e2e"

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.query_assertion_exempt(
        "browser test: the requests run in the live server thread"
    ),
]


def _canvas(gameday):
    """Two fields with ten games each: long enough to scroll."""
    nodes = []
    for f in range(2):
        nodes.append(
            {
                "id": f"field-{f}",
                "type": "field",
                "position": {"x": 0, "y": 0},
                "data": {"type": "field", "name": f"Feld {f + 1}", "order": f},
            }
        )
        nodes.append(
            {
                "id": f"stage-{f}",
                "type": "stage",
                "parentId": f"field-{f}",
                "position": {"x": 0, "y": 0},
                "data": {
                    "type": "stage",
                    "name": f"Gruppe {f + 1}",
                    "category": "preliminary",
                    "stageType": "STANDARD",
                    "order": 0,
                    "startTime": "10:00",
                },
            }
        )
        for g in range(10):
            nodes.append(
                {
                    "id": f"game-{f}-{g}",
                    "type": "game",
                    "parentId": f"stage-{f}",
                    "position": {"x": 0, "y": 0},
                    "data": {
                        "type": "game",
                        "stage": "Preliminary",
                        "stageType": "STANDARD",
                        "standing": f"Spiel {f}-{g}",
                        "fieldId": None,
                        "official": None,
                        "breakAfter": 0,
                        "homeTeamId": None,
                        "awayTeamId": None,
                        "homeTeamDynamic": None,
                        "awayTeamDynamic": None,
                        "startTime": f"{10 + g}:00",
                        "duration": 50,
                    },
                }
            )
    return {
        "metadata": {
            "id": gameday.pk,
            "name": gameday.name,
            "date": "2026-07-16",
            "start": "10:00",
            "format": "6_2",
            "author": gameday.author_id,
            "address": "",
            "season": gameday.season_id,
            "league": gameday.league_id,
            "status": "DRAFT",
        },
        "nodes": nodes,
        "edges": [],
        "globalTeams": [],
        "globalTeamGroups": [],
    }


@pytest.fixture
def editor_url(page: Page, live_server, settings):
    settings.DEMO_MODE = True
    os.makedirs(SCREENSHOT_DIR, exist_ok=True)
    user = User.objects.create_superuser(
        username="layout", password="password123", email="layout@test.com"
    )
    gameday = Gameday.objects.create(
        name="Simulationsspieltag Verbandsliga Nord",
        season=Season.objects.create(name="2026"),
        league=League.objects.create(name="Verbandsliga"),
        date="2026-07-16",
        start="10:00",
        author=user,
        status="DRAFT",
        format="6_2",
    )
    GamedayDesignerState.objects.create(gameday=gameday, state_data=_canvas(gameday))
    page.goto(f"{live_server.url}/login/")
    page.fill('input[name="username"]', "layout")
    page.fill('input[name="password"]', "password123")
    page.locator('form button[type="submit"]').click()
    page.wait_for_url(lambda url: "/login" not in url, timeout=10000)
    return f"{live_server.url}/gamedays/gameday/design/designer/{gameday.pk}"


def _overlap(a, b):
    return (
        a["x"] < b["x"] + b["width"] - 1
        and b["x"] < a["x"] + a["width"] - 1
        and a["y"] < b["y"] + b["height"] - 1
        and b["y"] < a["y"] + a["height"] - 1
    )


@pytest.mark.parametrize("width", [360, 390, 768, 1024, 1366, 1920])
def test_metadata_header_parts_do_not_overlap(page, editor_url, width):
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(editor_url)
    header = page.get_by_test_id("gameday-metadata-header")
    expect(header.get_by_test_id("publish-schedule-button")).to_be_visible(
        timeout=15000
    )
    page.screenshot(path=f"{SCREENSHOT_DIR}/metadata-{width}.png")

    parts = {
        "title": header.get_by_test_id("gameday-metadata-title"),
        "status": header.locator(".badge").first,
        "badges": header.get_by_test_id("validation-badges"),
        "date": header.get_by_test_id("gameday-metadata-date"),
        "button": header.get_by_test_id("publish-schedule-button"),
    }
    boxes = {name: part.bounding_box() for name, part in parts.items()}
    outer = header.bounding_box()
    for name, box in boxes.items():
        assert box["x"] >= outer["x"], name
        assert box["x"] + box["width"] <= outer["x"] + outer["width"], name
        for other, other_box in boxes.items():
            assert name == other or not _overlap(box, other_box), (name, other)


@pytest.mark.parametrize(
    ("name", "width", "height"), [("phone", 390, 844), ("desktop", 1366, 768)]
)
def test_toolbar_stays_below_the_site_header_when_scrolling(
    page, editor_url, name, width, height
):
    page.set_viewport_size({"width": width, "height": height})
    page.goto(editor_url)
    toolbar = page.get_by_test_id("app-toolbar")
    expect(toolbar).to_be_visible(timeout=15000)
    page.wait_for_timeout(500)
    top = toolbar.bounding_box()["y"]

    # Jumping to a game or a validation message uses scrollIntoView, which also
    # scrolls every "overflow: hidden" ancestor, up to the page itself.
    page.evaluate(
        "() => [...document.querySelectorAll('.list-designer-app__content *')]"
        ".at(-1).scrollIntoView({block: 'center'})"
    )
    page.wait_for_timeout(500)
    page.screenshot(path=f"{SCREENSHOT_DIR}/toolbar-{name}.png")

    header = page.locator(".site-header").bounding_box()
    box = toolbar.bounding_box()
    assert box["y"] == top
    assert abs(box["y"] - (header["y"] + header["height"])) <= 1
