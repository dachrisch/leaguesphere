"""The all-leagues gameday list at desktop and phone width."""

import datetime

import pytest
from django.core.cache import caches
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import Page, expect

from gamedays.constants import (
    LEAGUE_GAMEDAY_LIST,
    LEAGUE_GAMEDAY_LIST_AND_YEAR,
    LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
)
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    LeagueFactory,
    SeasonFactory,
)

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.query_assertion_exempt(
        "browser test: the requests run in the live server thread"
    ),
]

LONG_NAME = "Heimspieltag Mönchengladbach"
LEAGUES = 9


@pytest.fixture
def gamedays(settings):
    """One live gameday today, eight more in leagues of their own, and a week ago."""
    settings.LIVETICKER_V2_ENABLED = True
    caches["snapshot"].clear()
    today = timezone.localdate()
    season = SeasonFactory(name=str(today.year), slug=str(today.year))
    names = [LONG_NAME] + [f"Spieltag {number}" for number in range(1, LEAGUES)]
    for number, name in enumerate(names):
        league = LeagueFactory(name=f"Regionalliga Süd-West Staffel {number}")
        for date in (today, today - datetime.timedelta(days=7)):
            gameday = GamedayFactory(
                league=league,
                season=season,
                date=date,
                name=name,
                address="Sportzentrum am Fernmeldeturm, Mannheim-Neckarstadt",
            )
            if name == LONG_NAME and date == today:
                GameinfoFactory(gameday=gameday, status="1. Halbzeit")


def _open(page: Page, live_server, width, query=""):
    page.set_viewport_size({"width": width, "height": 844})
    page.goto(f"{live_server.url}{reverse(LEAGUE_GAMEDAY_LIST)}{query}")


def _background(locator):
    return locator.evaluate("tab => getComputedStyle(tab).backgroundColor")


def _assert_fits(page: Page):
    assert page.evaluate(
        "() => document.documentElement.scrollWidth"
        " <= document.documentElement.clientWidth"
    )


@pytest.mark.parametrize("width", [320, 390, 490, 768, 1280])
@pytest.mark.parametrize(
    "query", ["", "?view=past", "?isExtern=1"], ids=["upcoming", "past", "embed"]
)
def test_nothing_leaves_the_screen(page, live_server, gamedays, width, query):
    _open(page, live_server, width, query)

    _assert_fits(page)


@pytest.mark.parametrize("width", [390, 320])
def test_the_names_of_today_stay_readable_on_a_phone(
    page, live_server, gamedays, width
):
    _open(page, live_server, width)

    # The ticker chip wraps under the title instead of breaking its words.
    title = page.get_by_role("heading", name=LONG_NAME)
    assert title.bounding_box()["width"] >= 170
    chip = page.locator(".gameday-today .gb").bounding_box()
    assert chip["height"] >= 44


def test_the_leagues_are_one_closed_control_on_a_phone(page, live_server, gamedays):
    _open(page, live_server, 390)
    league = page.get_by_role("link", name="Regionalliga Süd-West Staffel 3")

    expect(page.get_by_role("complementary")).to_be_hidden()
    expect(league).to_have_count(0)
    control = page.get_by_text(f"Alle {LEAGUES} Ligen")
    assert control.bounding_box()["height"] >= 44
    control.focus()
    page.keyboard.press("Enter")
    league.click()

    year = timezone.localdate().year
    page.wait_for_url(
        "**"
        + reverse(
            LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
            kwargs={"season": year, "league": "Regionalliga Süd-West Staffel 3"},
        )
    )


def test_the_leagues_are_a_side_column_on_a_desktop(page, live_server, gamedays):
    _open(page, live_server, 1280)

    column = page.get_by_role("complementary", name="Liga")
    expect(column.get_by_role("link")).to_have_count(LEAGUES)
    expect(page.get_by_text(f"Alle {LEAGUES} Ligen")).to_be_hidden()
    today = page.locator(".gameday-today").bounding_box()
    assert column.bounding_box()["x"] < today["x"]


def test_views_leagues_and_seasons_work_without_a_script(
    browser, live_server, gamedays
):
    context = browser.new_context(java_script_enabled=False, locale="de-DE")
    page = context.new_page()
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"{live_server.url}{reverse(LEAGUE_GAMEDAY_LIST)}")

    page.get_by_text(f"Alle {LEAGUES} Ligen").click()
    expect(
        page.get_by_role("main").locator("details").get_by_role("link")
    ).to_have_count(LEAGUES)
    page.get_by_role("link", name="Vergangen", exact=True).click()
    expect(page.locator(".gameday-today")).to_have_count(0)
    year = (timezone.localdate() - datetime.timedelta(days=7)).year
    page.get_by_role("main").get_by_role("link", name=str(year), exact=True).click()
    page.wait_for_url(
        "**" + reverse(LEAGUE_GAMEDAY_LIST_AND_YEAR, kwargs={"season": year})
    )
    context.close()


@pytest.mark.parametrize("query", ["", "?isExtern=1"], ids=["page", "embed"])
def test_the_active_tab_stands_out(page, live_server, gamedays, query):
    _open(page, live_server, 390, query)
    tabs = page.locator(".gameday-tabs__link")

    assert _background(tabs.nth(0)) != _background(tabs.nth(1))
