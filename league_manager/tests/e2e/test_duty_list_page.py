""" "Alle Einsätze" in a real browser: sizes, contrast, overflow, foldouts."""

from datetime import date, timedelta

import pytest
from django.contrib.auth.models import User
from django.test import Client

from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameOfficialFactory,
    GameresultFactory,
    TeamFactory,
)
from league_manager.tests.e2e.test_brand_theme import DESKTOP, PHONE, _open, _unreadable
from league_manager.tests.table_entries import LONG_NAME, LONG_TEAM, LONG_WORD
from officials.constants import MOODLE_LOGGED_IN_USER
from officials.tests.setup_factories.factories_officials import OfficialFactory

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.query_assertion_exempt(
        "browser test: the queries are counted in officials/tests/test_duty_list.py"
    ),
]

YEAR = 2025
SMALL = """(elements) => elements.filter((e) => e.checkVisibility())
  .map((e) => [e.textContent.trim(), e.getBoundingClientRect()])
  .filter(([, box]) => box.height < 43.9 || box.width < 43.9)
  .map(([text, box]) => [text, box.width, box.height])"""


@pytest.fixture
def clients(db):
    team = TeamFactory(name="long", description=LONG_TEAM)
    word = TeamFactory(name="word", description=LONG_WORD)
    first, last = LONG_NAME.split(" ", 1)
    official = OfficialFactory(first_name=first, last_name=last, team=team)
    for number in range(12):
        gameday = GamedayFactory(
            date=date(YEAR, 6, 1) - timedelta(days=number),
            name=LONG_WORD if number == 0 else f"Spieltag {number}",
        )
        game = GameinfoFactory(gameday=gameday, officials=team, standing="Gruppe 1")
        for is_home, side in ((True, team), (False, word)):
            GameresultFactory(gameinfo=game, team=side, isHome=is_home)
        for position, person, name in (
            ("Referee", official, LONG_NAME),
            ("Down Judge", None, LONG_NAME),
            ("Side Judge", None, ""),
        ):
            GameOfficialFactory(
                gameinfo=game, position=position, official=person, name=name
            )
    staff, moodle = Client(), Client()
    staff.force_login(User.objects.create_user("staff", is_staff=True))
    session = moodle.session
    session[MOODLE_LOGGED_IN_USER] = official.pk
    session.save()
    return {"guest": Client(), "staff": staff, "official": moodle}


def _show(page, live_server, client, query="", size=PHONE):
    html = client.get(f"/officials/einsaetze/{YEAR}/{query}").content.decode()
    return _open(page, live_server, html, size)


@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["390px", "1280px"])
@pytest.mark.parametrize("who", ["guest", "staff", "official"])
def test_long_names_fit_and_everything_is_readable(
    page, live_server, clients, who, size
):
    for query in ("?q=Spieltag", "?page=2", "?q=nichts%20davon"):
        _show(page, live_server, clients[who], query, size)

        width = page.evaluate("document.documentElement.scrollWidth")
        assert width == size["width"], query
        assert _unreadable(page) == [], query


@pytest.mark.parametrize("who", ["guest", "staff", "official"])
def test_targets_are_large_enough_on_a_phone(page, live_server, clients, who):
    _show(page, live_server, clients[who], "?q=Spieltag")

    controls = page.locator(
        "main :is(.btn, summary, h3 a, .duty__person a, .duty-filters a,"
        " .nav-link, .page-link, input[type=search], .duty-search__result a)"
    )
    assert controls.count() > 10
    assert controls.evaluate_all(SMALL) == []


def test_a_long_team_has_a_line_of_its_own_on_a_phone(page, live_server, clients):
    _show(page, live_server, clients["staff"], "?q=Spieltag")
    line = page.locator(".duty:has(.duty__team)").first
    team = line.locator(".duty__team").bounding_box()
    position = line.locator(".duty__position").bounding_box()
    button = line.locator(".btn").last.bounding_box()

    assert team["x"] == position["x"]
    assert team["x"] + team["width"] == button["x"] + button["width"]
    assert team["y"] >= button["y"] + button["height"]


def test_a_gameday_anchor_clears_the_header(page, live_server, clients):
    _show(page, live_server, clients["staff"], "?open=1")
    title = page.locator("h3").nth(5)

    page.evaluate("(id) => { location.hash = id; }", title.get_attribute("id"))

    # Bootstrap scrolls smoothly: wait for the title to arrive below the header.
    page.wait_for_function(
        """(id) => {
          const top = document.getElementById(id).getBoundingClientRect().top;
          const header = document.querySelector("header.site-header");
          return header.getBoundingClientRect().bottom <= top && top < innerHeight / 2;
        }""",
        arg=title.get_attribute("id"),
        timeout=5000,
    )


def test_a_gameday_unfolds_and_a_link_to_its_line_opens_it(page, live_server, clients):
    _show(page, live_server, clients["staff"])
    second = page.locator(".duty-gameday").nth(1)
    line = second.locator(".duty").first

    assert page.locator(".duty-gameday").first.locator(".duty").first.is_visible()
    assert not line.is_visible()
    second.locator("summary").click()
    assert line.is_visible()
    second.locator("summary").click()

    # where a claim leads back to
    page.evaluate("(id) => { location.hash = id; }", line.get_attribute("id"))
    line.wait_for(state="visible")
    header = page.locator("header.site-header").bounding_box()
    assert line.bounding_box()["y"] >= header["y"] + header["height"]


def test_tab_follows_the_lines(page, live_server, clients):
    _show(page, live_server, clients["staff"], "?q=Spieltag")

    tops = page.locator(
        "main :is(a, summary, input[type=search], button)"
    ).evaluate_all(
        """(all) => all.filter((e) => e.checkVisibility() && !e.closest(".duty, .duty-search"))
             .map((e) => Math.round(e.getBoundingClientRect().top + scrollY))"""
    )
    assert tops == sorted(tops)
