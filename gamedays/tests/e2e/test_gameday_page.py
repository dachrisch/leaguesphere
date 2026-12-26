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
    # the status and the round are no team names
    page.get_by_label("Suche nach Teamname").fill("vorrunde")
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
@pytest.mark.parametrize("opened_by", ["mouse", "keyboard"])
@pytest.mark.parametrize("key", ["Escape", "Enter"])
@pytest.mark.query_assertion_exempt("browser test: requests run in the server thread")
def test_keys_right_after_opening_reach_the_delete_dialog(
    open_page, gameday, size, opened_by, key
):
    page = open_page(size, staff=True)
    page.get_by_role("button", name="Verwalten").click()
    panel = page.locator("#gameday-manage")
    expect(page.locator("#gameday-manage.show:not(.showing)")).to_be_visible()
    delete = page.get_by_role("button", name="Spieltag löschen")
    if opened_by == "mouse":
        delete.click()
    else:
        delete.focus()
        page.keyboard.press("Enter")
    # no waiting: the dialog has the focus at once
    focused = page.evaluate("document.activeElement.id")
    page.keyboard.press(key)

    assert focused == "cancelDelete"
    expect(page.locator("#deleteModal")).to_be_hidden()
    expect(panel).to_be_visible()
    expect(delete).to_be_focused()
    assert type(gameday).objects.filter(pk=gameday.pk).exists()
    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()


@pytest.mark.parametrize("section", SECTIONS)
@VIEWPORTS
def test_the_header_covers_nothing_after_a_jump(open_page, gameday, size, section):
    page = open_page(size, f"#{section}")
    page.wait_for_load_state("networkidle")
    header = page.locator(".site-header").bounding_box()
    title = page.locator("h1").bounding_box()
    assert title["y"] >= header["y"] + header["height"]

    game = gameday.gameinfo_set.last()
    page.evaluate(f"location.hash = 'game-{game.pk}'")
    row = page.locator(f"#game-{game.pk}")
    expect(row).to_be_in_viewport()
    header = page.locator(".site-header").bounding_box()
    assert row.bounding_box()["y"] >= header["y"] + header["height"]


@VIEWPORTS
def test_all_tabs_fit_beside_each_other(open_page, size):
    page = open_page(size)
    assert page.locator("[data-gameday-tabs]").evaluate(
        "bar => bar.scrollWidth <= bar.clientWidth"
    )
    expect(page.get_by_role("link", name="Vorrunden-Tabelle")).to_be_visible()


@VIEWPORTS
def test_embeds_fold_the_tables(open_page, size):
    page = open_page(size, "?isExtern=1")
    for name in ("spielplan", "links"):
        expect(page.locator(f"#{name} > h2")).to_be_visible()
    for name in ("vorrunden-tabelle", "abschlusstabelle", "statistik"):
        section = page.locator(f"#{name}")
        content = section.locator("> :not(summary)").first
        expect(content).to_be_hidden()
        section.locator("summary").click()
        expect(content).to_be_visible()
    _assert_no_sideways_scroll(page)


@VIEWPORTS
@pytest.mark.query_assertion_exempt("browser test: requests run in the server thread")
def test_without_javascript_everything_is_reachable(
    browser, live_server, gameday, client, size
):
    client.force_login(UserFactory(is_staff=True))
    name = django_settings.SESSION_COOKIE_NAME
    context = browser.new_context(
        java_script_enabled=False,
        locale="de-DE",
        viewport={"width": size[0], "height": size[1]},
    )
    context.add_cookies(
        [{"name": name, "value": client.cookies[name].value, "url": live_server.url}]
    )
    page = context.new_page()
    path = reverse(LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk})
    page.goto(f"{live_server.url}{path}")
    for section in SECTIONS:
        expect(page.locator(f"#{section} > h2")).to_be_visible()
    page.get_by_role("link", name="Spieltag bearbeiten").click(trial=True)
    for dead in (".gameday-manage-toggle", "#search", "#gameday-manage button"):
        for control in page.locator(dead).all():
            expect(control).to_be_hidden()
    # the panel is a block of its own between the header and the tabs
    panel, actions, tabs = (
        page.locator(part).bounding_box()
        for part in ("#gameday-manage", ".gameday-actions", "[data-gameday-tabs]")
    )
    assert actions["y"] + actions["height"] <= panel["y"]
    assert panel["y"] + panel["height"] <= tabs["y"]
    context.close()
