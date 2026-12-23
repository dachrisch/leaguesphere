"""The league dashboard and statistics page at desktop and phone width."""

import datetime
import re

import pytest
from django.core.cache import caches
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import Page, expect

from gameevents.service.vocabulary import (
    INTERCEPTION,
    PAT1,
    SAFETY_2,
    TOUCHDOWN,
)
from gamedays.constants import (
    LEAGUE_GAMEDAY_LEAGUE_STATISTICS,
    LEAGUE_GAMEDAY_LIST_AND_YEAR,
    LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
)
from gamedays.models import Gameinfo
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
    TeamLogFactory,
)
from league_table.models import LeagueRulesetTieBreak
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
    TieBreakStepFactory,
)

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.query_assertion_exempt(
        "browser test: the requests run in the live server thread"
    ),
]

DESKTOP = (1280, 800)
PHONE = (390, 844)
VIEWPORTS = pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["1280", "390"])

LEAGUE = "Regionalliga Süd-West"
# Long names are what pushes a phone layout sideways.
TEAMS = (
    "Rhein-Neckar Bandits Mannheim",
    "Kurpfalz Defenders Heidelberg",
    "Stuttgart Scorpions Flag",
    "Ludwigsburg Bulldogs",
    "Saarland Hurricanes Saarbrücken",
    "Freiburg Sacristans",
)
GROUPS = ("Gruppe 1", "Gruppe 2")


def _gameday(league, season, date, name):
    return GamedayFactory(
        league=league,
        season=season,
        date=date,
        name=name,
        address="Sportzentrum am Fernmeldeturm, Mannheim-Neckarstadt",
    )


def _game(gameday, home, away, standing, score, status=Gameinfo.STATUS_COMPLETED):
    gameinfo = GameinfoFactory(
        gameday=gameday, status=status, stage="Hauptrunde", standing=standing
    )
    for team, own, other, is_home in (
        (home, score[0], score[1], True),
        (away, score[1], score[0], False),
    ):
        GameresultFactory(
            gameinfo=gameinfo, team=team, fh=own, sh=0, pa=other, isHome=is_home
        )
    return gameinfo


@pytest.fixture
def season_year():
    """Last year: its gamedays are all in the past on whatever day this runs."""
    return timezone.localdate().year - 1


@pytest.fixture
def league(season_year):
    """Two seasons of one league: standings, statistics and past gamedays in
    ``season_year``, one gameday still to come in the year after next."""
    league = LeagueFactory(name=LEAGUE)
    teams = [TeamFactory(name=name, description=name) for name in TEAMS]
    ruleset = None
    for year in (season_year - 1, season_year):
        season = SeasonFactory(name=str(year), slug=str(year))
        config = LeagueSeasonConfigFactory(
            league=league, season=season, **({"ruleset": ruleset} if ruleset else {})
        )
        ruleset = config.ruleset
        config.leagues_for_league_points.add(league)
        LeagueRulesetTieBreak.objects.get_or_create(
            ruleset=config.ruleset,
            step=TieBreakStepFactory(key="win_quotient"),
            defaults={"order": 1, "sort_order": "descending"},
        )
        SeasonLeagueTeamFactory(season=season, league=league, teams=teams)
        for month in range(4, 9):
            gameday = _gameday(
                league,
                season,
                datetime.date(year, month, 12),
                f"{month - 3}. Spieltag Regionalliga",
            )
            for standing, group in zip(GROUPS, (teams[:3], teams[3:])):
                for home, away in (
                    (group[0], group[1]),
                    (group[1], group[2]),
                    (group[2], group[0]),
                ):
                    gameinfo = _game(gameday, home, away, standing, (21, 14))
                    # One of each, so that every statistics tab has a table.
                    for player, event, value in (
                        (7, TOUCHDOWN, 6),
                        (12, PAT1, 1),
                        (23, INTERCEPTION, 0),
                        (41, SAFETY_2, 2),
                    ):
                        TeamLogFactory(
                            gameinfo=gameinfo,
                            team=home,
                            player=player,
                            event=event,
                            value=value,
                            sequence=1,
                            half=1,
                        )
    upcoming = timezone.localdate().year + 1
    _gameday(
        league,
        SeasonFactory(name=str(upcoming), slug=str(upcoming)),
        datetime.date(upcoming, 5, 9),
        "Saisonauftakt Regionalliga Süd-West",
    )
    return league


@pytest.fixture
def open_page(page: Page, live_server, league):
    def _open(url_name, year, size):
        page.set_viewport_size({"width": size[0], "height": size[1]})
        path = reverse(url_name, kwargs={"season": year, "league": league.name})
        page.goto(f"{live_server.url}{path}")
        # Tabs and drop-downs are Bootstrap's: wait for its script.
        page.wait_for_function("() => window.bootstrap !== undefined")
        return page

    return _open


def _assert_fits(page: Page):
    """Neither the page nor a visible table scrolls sideways."""
    too_wide = page.evaluate("""() => {
          const root = document.documentElement;
          return [root, ...document.querySelectorAll('.table-responsive')]
            .filter(el => el.offsetParent !== null || el === root)
            .filter(el => el.scrollWidth > el.clientWidth)
            .map(el => `${el.tagName}.${el.className}: ${el.scrollWidth} > ${el.clientWidth}`);
        }""")
    assert too_wide == []


def _open_every_tab(page: Page, within: str = "body") -> int:
    """Click through all visible tabs, checking the width on each.

    Returns how many were clicked, so that a tab hidden by an earlier click
    cannot be skipped unnoticed.
    """
    tabs = page.locator(f'{within} [data-bs-toggle="tab"]')
    clicked = 0
    for index in range(tabs.count()):
        tab = tabs.nth(index)
        if not tab.is_visible():
            continue
        tab.click()
        expect(tab).to_have_attribute("aria-selected", "true")
        expect(page.locator(tab.get_attribute("data-bs-target"))).to_be_visible()
        _assert_fits(page)
        clicked += 1
    return clicked


@VIEWPORTS
def test_dashboard_fits_and_its_tabs_switch(open_page, season_year, size):
    page = open_page(LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE, season_year, size)

    expect(page.get_by_role("heading", name=LEAGUE)).to_be_visible()
    expect(page.locator("#past-gamedays")).to_be_visible()
    # Standings have tabs per group at every width.
    expect(page.get_by_role("tab", name=GROUPS[1])).to_be_visible()
    _assert_fits(page)
    # Every tab visible before the clicks is clicked: a click that hides a
    # later tab must not silently skip it.
    visible_tabs = page.locator('body [data-bs-toggle="tab"]:visible').count()
    assert _open_every_tab(page) == visible_tabs


@pytest.mark.parametrize(
    "prefix, panes",
    [
        ("team-stats", ("points", "interceptions", "allowed")),
        ("player-stats", ("scorers", "interceptions")),
    ],
)
def test_statistic_lists_are_tabs_on_a_phone_and_columns_on_a_desktop(
    open_page, season_year, prefix, panes
):
    page = open_page(LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE, season_year, PHONE)
    first, second = (page.locator(f"#{prefix}-{pane}") for pane in panes[:2])

    expect(second).to_be_hidden()
    page.locator(f"#{prefix}-{panes[1]}-tab").click()
    expect(second).to_be_visible()
    expect(first).to_be_hidden()

    page.set_viewport_size({"width": DESKTOP[0], "height": DESKTOP[1]})
    for pane in panes:
        expect(page.locator(f"#{prefix}-{pane}-tab")).to_be_hidden()
        expect(page.locator(f"#{prefix}-{pane}")).to_be_visible()


@VIEWPORTS
def test_upcoming_gameday_fits(open_page, size):
    year = timezone.localdate().year + 1
    page = open_page(LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE, year, size)

    expect(page.get_by_text("Saisonauftakt Regionalliga Süd-West")).to_be_visible()
    _assert_fits(page)


@VIEWPORTS
def test_live_gameday_fits(open_page, league, settings, size):
    # The live tile comes from the v2 ticker status, which is cached for 30 s.
    settings.LIVETICKER_V2_ENABLED = True
    caches["snapshot"].clear()
    today = timezone.localdate()
    season = SeasonFactory(name=str(today.year), slug=str(today.year))
    gameday = _gameday(league, season, today, "Heimspieltag der Bandits")
    home, away = (TeamFactory(name=name) for name in TEAMS[:2])
    _game(gameday, home, away, GROUPS[0], (14, 7), status="1. Halbzeit")

    page = open_page(LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE, today.year, size)

    expect(page.get_by_text("14 : 7")).to_be_visible()
    _assert_fits(page)


@VIEWPORTS
@pytest.mark.parametrize(
    "url_name",
    [LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE, LEAGUE_GAMEDAY_LEAGUE_STATISTICS],
    ids=["dashboard", "statistics"],
)
def test_season_drop_down_navigates(open_page, season_year, league, url_name, size):
    page = open_page(url_name, season_year, size)

    page.get_by_role("button", name=f"Saison: {season_year}").click()
    page.get_by_role("link", name=str(season_year - 1), exact=True).click()

    expected = reverse(
        url_name, kwargs={"season": season_year - 1, "league": league.name}
    )
    expect(page).to_have_url(re.compile(f"{re.escape(expected)}$"))
    expect(
        page.get_by_role("button", name=f"Saison: {season_year - 1}")
    ).to_be_visible()


@VIEWPORTS
def test_statistics_page_fits_and_its_tabs_switch(open_page, season_year, size):
    page = open_page(LEAGUE_GAMEDAY_LEAGUE_STATISTICS, season_year, size)

    expect(page.locator("#players")).to_be_visible()
    _assert_fits(page)
    # The five player statistics; "#players" is hidden once Teams is open.
    assert _open_every_tab(page, "#players") == 5
    page.locator("#teams-tab").click()
    expect(page.locator("#teams")).to_be_visible()
    expect(page.locator("#teams").get_by_text(TEAMS[0])).to_be_visible()
    _assert_fits(page)


@VIEWPORTS
def test_calendar_menu_copies_the_feed_link(open_page, season_year, league, size):
    page = open_page(LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE, season_year, size)
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])

    page.get_by_role("button", name="Kalender").click()
    subscribe = page.get_by_role("link", name="Im Kalender abonnieren")
    expect(subscribe).to_have_attribute("href", re.compile(r"^webcal://"))
    page.get_by_role("button", name="Link kopieren").click()

    expect(page.get_by_text("Link kopiert.")).to_be_visible()
    copied = page.evaluate("() => navigator.clipboard.readText()")
    assert copied.endswith(f"/liveticker/calendar/league/{league.pk}.ics")
    _assert_fits(page)
    menu = page.locator(".dashboard-calendar").bounding_box()
    assert menu["x"] >= 0 and menu["x"] + menu["width"] <= size[0]


@pytest.mark.parametrize(
    "clipboard",
    ["undefined", "{ writeText: () => Promise.reject(new Error('denied')) }"],
    ids=["no-clipboard", "rejected"],
)
def test_calendar_menu_shows_the_link_when_copying_fails(
    open_page, season_year, league, page, clipboard
):
    page.add_init_script(
        "Object.defineProperty(navigator, 'clipboard',"
        f" {{ get: () => ({clipboard}) }});"
    )
    open_page(LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE, season_year, PHONE)

    page.get_by_role("button", name="Kalender").click()
    page.get_by_role("button", name="Link kopieren").click()

    status = page.locator(".dashboard-calendar [role=status]")
    expect(status).to_contain_text("Kopieren nicht möglich.")
    expect(status).to_contain_text(f"/liveticker/calendar/league/{league.pk}.ics")


def test_team_block_link_opens_the_team_statistics(open_page, season_year):
    page = open_page(LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE, season_year, DESKTOP)

    page.locator('a[href$="/statistics#teams"]').click()

    expect(page.locator("#teams")).to_be_visible()
    expect(page.locator("#teams-tab")).to_have_attribute("aria-selected", "true")


@pytest.mark.parametrize("width", [390, 320])
def test_gameday_list_keeps_names_readable_on_a_phone(
    open_page, page, live_server, league, settings, width
):
    settings.LIVETICKER_V2_ENABLED = True
    caches["snapshot"].clear()
    today = timezone.localdate()
    season = SeasonFactory(name=str(today.year), slug=str(today.year))
    gameday = _gameday(league, season, today, "Heimspieltag Mönchengladbach")
    home, away = (TeamFactory(name=name) for name in TEAMS[:2])
    _game(gameday, home, away, GROUPS[0], (14, 7), status="1. Halbzeit")
    for number in range(8):
        other = LeagueFactory(name=f"Regionalliga Staffel {number}")
        _gameday(other, season, today, f"Spieltag {number}")

    page.set_viewport_size({"width": width, "height": 844})
    path = reverse(LEAGUE_GAMEDAY_LIST_AND_YEAR, kwargs={"season": today.year})
    page.goto(f"{live_server.url}{path}")

    title = page.get_by_text("Heimspieltag Mönchengladbach").locator("..")
    # The ticker chip wraps under the row instead of taking the title's width.
    assert title.bounding_box()["width"] >= width - 150
    # Nine league pills stay one scrollable row.
    assert page.locator("[data-league-pills]").bounding_box()["height"] < 60
    assert page.evaluate(
        "() => document.documentElement.scrollWidth"
        " <= document.documentElement.clientWidth"
    )
