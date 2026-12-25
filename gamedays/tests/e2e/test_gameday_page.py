"""The gameday page in a browser: tabs, search, admin panel, phone entries."""

import re

import pytest
from django.conf import settings as django_settings
from django.urls import reverse
from playwright.sync_api import Page, expect

from gamedays.constants import LEAGUE_GAMEDAY_DETAIL
from gamedays.models import Gameinfo
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    TeamFactory,
    UserFactory,
)

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.query_assertion_exempt(
        "browser test: the requests run in the live server thread"
    ),
]

SIZES = {"390": (390, 844), "490": (490, 844), "1280": (1280, 800)}
VIEWPORTS = pytest.mark.parametrize("size", SIZES.values(), ids=SIZES.keys())
SECTIONS = ["spielplan", "vorrunden-tabelle", "abschlusstabelle", "statistik", "links"]
LONG_NAMES = (
    "Spielgemeinschaft Rhein-Neckar Bandits Mannheim-Ludwigshafen",
    "Donaudampfschifffahrtsgesellschaft Regensburg",
)


@pytest.fixture
def gameday():
    gameday = GamedayFactory(name="Achter Spieltag der Regionalliga Süd-West")
    long = [TeamFactory(name=name, description=name) for name in LONG_NAMES]
    short = [TeamFactory(name=name, description=name) for name in ("Adler", "Falken")]
    for hour, (home, away), status in (
        (10, long, Gameinfo.STATUS_COMPLETED),
        (12, short, Gameinfo.STATUS_PUBLISHED),
    ):
        game = GameinfoFactory(
            gameday=gameday,
            scheduled=f"{hour}:00",
            status=status,
            stage="Vorrunde",
            standing="Gruppe 1",
        )
        GameresultFactory(gameinfo=game, team=home, fh=13, sh=6, pa=7, isHome=True)
        GameresultFactory(gameinfo=game, team=away, fh=7, sh=0, pa=19, isHome=False)
    return gameday


@pytest.fixture
def open_page(page: Page, live_server, gameday, client):
    def _open(size=SIZES["390"], suffix="", staff=False):
        if staff:
            client.force_login(UserFactory(is_staff=True))
            page.context.add_cookies(
                [
                    {
                        "name": django_settings.SESSION_COOKIE_NAME,
                        "value": client.cookies[
                            django_settings.SESSION_COOKIE_NAME
                        ].value,
                        "url": live_server.url,
                    }
                ]
            )
        page.set_viewport_size({"width": size[0], "height": size[1]})
        path = reverse(LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk})
        page.goto(f"{live_server.url}{path}{suffix}")
        return page

    return _open


def _assert_no_sideways_scroll(page):
    assert page.evaluate(
        "document.documentElement.scrollWidth <= document.documentElement.clientWidth"
    )


@VIEWPORTS
def test_tabs_show_one_section_and_keep_the_page_width(open_page, size):
    page = open_page(size)
    for name in SECTIONS:
        page.locator(f'[data-gameday-tabs] a[href="#{name}"]').click()
        for other in SECTIONS:
            expect(page.locator(f"#{other}")).to_be_visible(visible=other == name)
        current = page.locator("[data-gameday-tabs] [aria-current]")
        expect(current).to_have_attribute("href", f"#{name}")
        _assert_no_sideways_scroll(page)
    page.go_back()
    expect(page.locator("#statistik")).to_be_visible()


def test_an_address_with_a_hash_opens_its_section(open_page, gameday):
    page = open_page(suffix="#links")
    expect(page.locator("#links")).to_be_visible()
    expect(page.locator("#spielplan")).to_be_hidden()
    expect(page.locator('[data-gameday-tabs] a[href="#links"]')).to_be_in_viewport()

    game = gameday.gameinfo_set.last()
    page.evaluate(f"location.hash = 'game-{game.pk}'")
    expect(page.locator(f"#game-{game.pk}")).to_be_in_viewport()


@VIEWPORTS
def test_the_search_filters_games(open_page, size):
    page = open_page(size)
    rows = page.locator("#schedule tbody tr")
    page.get_by_label("Suche nach Teamname").fill("falk")
    expect(rows.nth(0)).to_be_hidden()
    expect(rows.nth(1)).to_be_visible()
    page.get_by_label("Suche nach Teamname").fill("niemand")
    expect(page.get_by_role("status")).to_have_text("Kein Spiel passt zu deiner Suche.")
    page.get_by_label("Suche nach Teamname").fill("")
    expect(rows.nth(0)).to_be_visible()
    expect(rows.nth(1)).to_be_visible()


def test_points_stand_beside_their_team_on_phones(open_page):
    page = open_page()
    row = page.locator("#schedule tbody tr").nth(1)
    for team, points in (
        (".schedule-home", ".schedule-points-home"),
        (".schedule-away", ".schedule-points-away"),
    ):
        name, score = (row.locator(part).bounding_box() for part in (team, points))
        assert abs(name["y"] - score["y"]) < 6
        assert score["x"] > name["x"]
    # the rows are grids here, their roles still make a table
    expect(page.get_by_role("table").get_by_role("row")).to_have_count(3)


@VIEWPORTS
def test_the_admin_panel_and_its_delete_dialog(open_page, size):
    page = open_page(size, staff=True)
    toggle = page.get_by_role("button", name="Verwalten")
    toggle.click()
    panel = page.locator("#gameday-manage.show:not(.showing)")
    expect(panel).to_be_visible()
    box = panel.bounding_box()
    if size[0] < 768:
        assert box["width"] == size[0]
    else:
        assert box["width"] < size[0] / 2 and box["height"] == size[1]
    _assert_no_sideways_scroll(page)

    delete = page.get_by_role("button", name="Spieltag löschen")
    delete.click()
    dialog = page.locator("#deleteModal")
    expect(dialog).to_contain_text("Achter Spieltag der Regionalliga Süd-West")
    expect(dialog.locator("form")).to_have_attribute("action", re.compile("/delete/$"))
    # a trial click fails when the panel or a backdrop covers the button
    dialog.get_by_role("button", name="Ja, löschen").click(trial=True)
    dialog.get_by_role("button", name="Abbrechen").click()
    expect(dialog).to_be_hidden()
    expect(panel).to_be_visible()
    expect(delete).to_be_focused()

    page.keyboard.press("Tab")
    expect(panel.get_by_role("button", name="Fertig")).to_be_focused()
    page.keyboard.press("Shift+Tab")
    expect(delete).to_be_focused()

    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    expect(toggle).to_be_focused()
    assert page.evaluate("getComputedStyle(document.body).overflowY") != "hidden"


@VIEWPORTS
def test_embeds_show_every_section(open_page, size):
    page = open_page(size, "?isExtern=1")
    for name in SECTIONS:
        expect(page.locator(f"#{name} > h2")).to_be_visible()
    _assert_no_sideways_scroll(page)


# query-assertion-exempt: browser test, the requests run in the live server thread
def test_without_javascript_everything_is_reachable(
    browser, live_server, gameday, client
):
    client.force_login(UserFactory(is_staff=True))
    name = django_settings.SESSION_COOKIE_NAME
    context = browser.new_context(java_script_enabled=False, locale="de-DE")
    context.add_cookies(
        [{"name": name, "value": client.cookies[name].value, "url": live_server.url}]
    )
    page = context.new_page()
    path = reverse(LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk})
    page.goto(f"{live_server.url}{path}")
    for section in SECTIONS:
        expect(page.locator(f"#{section} > h2")).to_be_visible()
    expect(page.get_by_role("link", name="Spieltag bearbeiten")).to_be_visible()
    expect(page.locator("#search")).to_be_hidden()
    context.close()
