""" "Alle Einsätze": grouping by gameday, order, pages, filters and search."""

import re
from datetime import date, datetime, timedelta
from unittest import mock
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from bs4 import BeautifulSoup
from django.contrib.auth.models import User
from django.core.cache import cache
from django.http import QueryDict
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON
from gamedays.models import Gameday, GameOfficial
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameOfficialFactory,
    GameresultFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.constants import MOODLE_LOGGED_IN_USER
from officials.service.duty_list import GamedayEntry, group_duties, search_term
from officials.tests.setup_factories.factories_officials import OfficialFactory
from officials.duty_views import _may_cache_list

YEAR = 2026
TODAY = date(YEAR, 6, 15)
URL = f"/officials/einsaetze/{YEAR}/"
CREW = ("Referee", "Down Judge", "Field Judge", "Side Judge")
CLAIM = "view-officials-selfservice-claim"


class DutyListBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.crew = TeamFactory(name="crew", description="Crew Team")
        cls.falcons = TeamFactory(name="falcons", description="Walldorf Falcons")
        cls.eagles = TeamFactory(name="eagles", description="Bonn Eagles")
        cls.alex = OfficialFactory(
            first_name="Alex", last_name="Berger", team=cls.falcons
        )
        cls.kim = OfficialFactory(first_name="Kim", last_name="Lange", team=cls.eagles)
        cls.staff = User.objects.create_user("staff", is_staff=True)

    def setUp(self):
        cache.clear()
        pin_request_path_caches()
        today = mock.patch(
            "officials.duty_views.timezone.localdate", return_value=TODAY
        )
        today.start()
        self.addCleanup(today.stop)
        self.addCleanup(cache.clear)

    def gameday(self, day, name="Spieltag", **extra):
        return GamedayFactory(date=day, name=name, author=self.staff, **extra)

    def game(self, gameday, *rows, start="10:00", field=1, teams=None):
        """``rows``: (position, official or None, typed name)."""
        game = GameinfoFactory(
            gameday=gameday,
            scheduled=start,
            field=field,
            officials=self.crew,
            standing="Gruppe 1",
        )
        for is_home, team in zip((True, False), teams or (self.falcons, self.eagles)):
            GameresultFactory(gameinfo=game, team=team, isHome=is_home)
        for position, official, name in rows:
            GameOfficialFactory(
                gameinfo=game, position=position, official=official, name=name
            )
        return game

    def staff_client(self):
        client = Client()
        client.force_login(self.staff)
        return client

    def moodle_client(self, official):
        client = Client()
        session = client.session
        session[MOODLE_LOGGED_IN_USER] = official.pk
        session.save()
        return client

    @staticmethod
    def names(response):
        return [
            gameday["name"]
            for section in response.context["sections"]
            for gameday in section["gamedays"]
        ]

    @staticmethod
    def soup(response):
        return BeautifulSoup(response.content.decode(), "html.parser")

    @staticmethod
    def text(element):
        return " ".join(element.get_text(" ").split())

    def shown(self, client, **query):
        response = client.get(URL, query)
        return sorted(row["position"] for row in response.context["object_list"])


class TestGrouping(DutyListBase):
    def test_today_and_later_come_first_then_the_newest_gameday(self):
        for days, name in ((-30, "old"), (-1, "new"), (9, "later"), (0, "today")):
            gameday = self.gameday(TODAY + timedelta(days=days), name)
            self.game(gameday, ("Referee", None, "x"))

        # gamedays, rows, rollout rows, years, the league menu
        with self.assertNumQueries(5):
            response = Client().get(URL)

        assert self.names(response) == ["today", "later", "new", "old"]
        page = self.soup(response)
        assert [self.text(title) for title in page.select("main h2")] == [
            "Heute und demnächst",
            "Vergangene Spieltage",
        ]
        assert [title.name for title in page.select("main :is(h1, h2, h3, h4)")] == (
            ["h1"] + ["h2", "h3", "h4", "h3", "h4"] * 2
        )

    # query-assertion-exempt: order and markup; the query counts are in TestPages
    def test_games_by_start_and_field_and_the_crew_in_its_order(self):
        gameday = self.gameday(TODAY - timedelta(days=1), "Final 8")
        self.game(gameday, ("Referee", None, "x"), start="12:00")
        self.game(gameday, ("Referee", None, "x"), start="09:00", field=2)
        self.game(
            gameday,
            ("Timer", None, "x"),
            *((position, None, "x") for position in reversed(CREW)),
            ("Scorecard Judge", None, "x"),
            start="09:00",
        )

        page = self.soup(Client().get(URL))

        games = page.select(".duty-game")
        assert [self.text(game.h4) for game in games] == [
            "09:00, Feld 1",
            "09:00, Feld 2",
            "12:00, Feld 1",
        ]
        positions = games[0].select(".duty__position")
        assert [self.text(position) for position in positions] == [*CREW, "Timer"]

    # query-assertion-exempt: markup; the query counts are in TestPages
    def test_a_gameday_says_what_a_row_of_the_old_table_said(self):
        gameday = self.gameday(TODAY - timedelta(days=1), "Final 8")
        game = self.game(
            gameday,
            ("Referee", self.alex, "Alex B."),
            ("Down Judge", None, "Kim Lange"),
            ("Side Judge", None, None),
        )

        page = self.soup(self.staff_client().get(URL))

        section = page.select_one(".duty-gameday")
        title = section.select_one("h3 a")
        assert title["href"] == f"/gamedays/gameday/{gameday.pk}/"
        head = self.text(section.select_one(".duty-gameday__head"))
        assert head == f"Final 8 So, 14. Juni {YEAR} · {gameday.league.name} 2 offen"
        about = self.text(section.select_one(".duty-game__head"))
        assert "Walldorf Falcons gegen Bonn Eagles" in about
        assert "Gruppe 1" in about and f"#{game.pk}" in about
        crew = section.select_one(".duty-game__head a")
        assert self.text(crew) == "Crew Team"
        assert crew["href"] == f"/officials/team/{self.crew.pk}/gamelist/{YEAR}/"
        people = [self.text(row) for row in section.select(".duty__person")]
        assert people == ["Alex Berger", "Kim Lange ?", "Nicht besetzt"]
        teams = [self.text(team) for team in section.select(".duty__team")]
        assert teams == ["Walldorf Falcons"]
        profile = section.select_one(".duty__person a")
        assert profile["href"] == (
            f"/officials/profile/{self.alex.pk}/gamelist/{YEAR}/"
        )

    # query-assertion-exempt: markup; the query counts are in TestPages
    def test_a_game_without_teams_is_not_called_none(self):
        gameday = self.gameday(TODAY)
        self.game(gameday, ("Referee", None, "x"), teams=(None, None))

        about = self.soup(Client().get(URL)).select_one(".duty-game__head")

        assert "– gegen –" in self.text(about)
        assert "None" not in self.text(about)

    # query-assertion-exempt: markup; the query counts are in TestPages
    def test_only_the_first_gameday_and_ones_own_are_open(self):
        for days in range(1, 5):
            official = self.kim if days == 3 else self.alex
            self.game(
                self.gameday(TODAY - timedelta(days=days)), ("Referee", official, "x")
            )
        client = self.moodle_client(self.kim)

        def expanded(url):
            details = self.soup(client.get(url)).select(".duty-gameday details")
            return ["open" in detail.attrs for detail in details]

        assert expanded(URL) == [True, False, True, False]
        # whoever filters or searches wants to see the hits
        assert expanded(f"{URL}?q=Spieltag") == [True] * 4
        team = f"/officials/team/{self.falcons.pk}/gamelist/{YEAR}/"
        assert expanded(team) == [True] * 3

    # query-assertion-exempt: a visibility check
    def test_a_draft_stays_hidden(self):
        draft = self.gameday(TODAY, "secret", status=Gameday.STATUS_DRAFT)
        self.game(draft, ("Referee", None, "x"))

        for query in ({}, {"q": "secret"}):
            response = Client().get(URL, query)
            assert self.names(response) == []
            assert "0 offen" not in response.content.decode()
        assert self.names(self.staff_client().get(URL)) == ["secret"]


def test_a_gameday_whose_rows_are_gone_by_now_is_left_out():
    entry = GamedayEntry(id=1, upcoming=False, duties=1, open=1)
    assert group_duties([entry], [], expand_all=False) == []


class TestPages(DutyListBase):
    def fill(self, gamedays, games=1):
        for number in range(gamedays):
            gameday = self.gameday(
                TODAY - timedelta(days=number + 1), f"Tag {number:02}"
            )
            for game in range(games):
                self.game(
                    gameday,
                    *((position, self.alex, "x") for position in CREW[:2]),
                    *((position, None, "Kim Lange") for position in CREW[2:]),
                    start=f"{9 + game:02}:00",
                )

    def test_a_page_holds_ten_whole_gamedays(self):
        self.fill(12, games=3)

        with self.assertNumQueries(5):
            first = Client().get(URL)
        pin_request_path_caches()
        with self.assertNumQueries(5):
            second = Client().get(URL, {"page": 2})

        assert self.names(first) == [f"Tag {number:02}" for number in range(10)]
        assert self.names(second) == ["Tag 10", "Tag 11"]
        assert len(first.context["object_list"]) == 10 * 3 * 4
        assert len(second.context["object_list"]) == 2 * 3 * 4

    # query-assertion-exempt: page numbers; the query counts are above and below
    def test_a_page_that_is_not_there_shows_the_nearest(self):
        self.fill(11)

        for page, number in (("abc", 1), ("", 1), ("99", 2), ("-1", 2), ("0", 2)):
            response = Client().get(URL, {"page": page})
            assert response.context["page_obj"].number == number, page

    def test_the_query_count_does_not_depend_on_the_rows(self):
        visitors = {
            "guest": (Client, 5),
            "staff": (self.staff_client, 7),
            "official": (lambda: self.moodle_client(self.alex), 11),
        }
        for games in (1, 4):
            self.fill(12, games=games)
            for name, (client_of, queries) in visitors.items():
                client = client_of()
                # looking for names asks for the names, once; not for a guest
                names = 0 if name == "guest" else 1
                for query, extra in (
                    ("", 0),
                    ("?open=1", 0),
                    ("?q=Eagles", names),
                    ("?q=Tag&open=1&page=2", names),
                ):
                    pin_request_path_caches()
                    label = f"{name} {query} {games}"
                    with self.assertNumQueries(queries + extra, msg=label):
                        client.get(URL + query)

    # query-assertion-exempt: links; the query counts are above
    def test_the_page_links_keep_filters_and_search(self):
        self.fill(11)

        page = self.soup(self.staff_client().get(f"{URL}?open=1&q=Tag"))

        nav = page.select_one("nav:has(> .pagination)")
        assert self.text(nav.select_one("[aria-current=page]")) == "1"
        links = nav.select("a")
        assert [self.text(link) for link in links] == ["2", "Nächste"]
        for link in links:
            assert link["href"] == f"{URL}?open=1&q=Tag&page=2"

    # query-assertion-exempt: markup; the query counts are above
    def test_one_page_needs_no_page_links(self):
        self.fill(1)

        assert not self.soup(Client().get(URL)).select(".pagination")


class TestFilters(DutyListBase):
    def setUp(self):
        super().setUp()
        self.game(
            self.gameday(TODAY - timedelta(days=1), "Final 8"),
            ("Referee", self.alex, "x"),
            ("Down Judge", None, "Alex Berger"),
            ("Field Judge", None, "Kim Lange"),
        )
        self.game(
            self.gameday(TODAY - timedelta(days=2), "Final 4"),
            ("Side Judge", self.kim, "x"),
        )

    def filters(self, response):
        """{label: (address, chosen)}"""
        return {
            self.text(link): (link["href"], link.get("aria-current") == "true")
            for link in self.soup(response).select(".duty-filters a")
        }

    # query-assertion-exempt: links and rows; the query counts are in TestPages
    def test_filters_are_links_that_combine_and_keep_season_and_search(self):
        client = self.moodle_client(self.alex)

        assert self.filters(client.get(URL)) == {
            "Alle": (URL, True),
            "Offen (2)": (f"{URL}?open=1", False),
            "Meine": (f"{URL}?mine=1", False),
        }
        assert self.filters(client.get(f"{URL}?mine=1&q=Final")) == {
            "Alle": (f"{URL}?q=Final", False),
            "Offen (1)": (f"{URL}?mine=1&open=1&q=Final", False),
            "Meine": (f"{URL}?q=Final", True),
        }
        assert self.filters(client.get(f"{URL}?mine=1&open=1")) == {
            "Alle": (URL, False),
            "Offen (1)": (f"{URL}?mine=1", True),
            "Meine": (f"{URL}?open=1", True),
        }

    # query-assertion-exempt: links and rows; the query counts are in TestPages
    def test_the_filters_narrow_rows_and_gamedays(self):
        client = self.moodle_client(self.alex)

        assert self.shown(client, open=1) == ["Down Judge", "Field Judge"]
        assert self.names(client.get(URL, {"open": 1})) == ["Final 8"]
        summary = self.soup(client.get(URL, {"open": 1})).select_one(
            ".duty-gameday summary"
        )
        assert self.text(summary) == "Spiele: 1, Einsätze: 2 : Final 8"
        assert self.shown(client, mine=1) == ["Down Judge", "Referee"]
        assert self.shown(client, mine=1, open=1) == ["Down Judge"]

    # query-assertion-exempt: links and rows; the query counts are in TestPages
    def test_a_team_keeps_its_page(self):
        url = f"/officials/team/{self.crew.pk}/gamelist/{YEAR}/"

        filters = self.filters(self.staff_client().get(url))

        assert filters == {
            "Alle": (url, True),
            "Offen (2)": (f"{url}?open=1", False),
        }

    # query-assertion-exempt: links; the query counts are in TestPages
    def test_a_guest_gets_the_filters_only_to_leave_one(self):
        assert self.filters(Client().get(URL)) == {}
        assert self.filters(Client().get(f"{URL}?open=1")) == {
            "Alle": (URL, False),
            "Offen (2)": (URL, True),
        }

    # query-assertion-exempt: links; the query counts are in TestPages
    def test_claiming_leads_back_to_the_same_page_and_gameday(self):
        row = GameOfficial.objects.get(name="Kim Lange")
        address = f"{URL}?open=1&q=Final"
        client = self.staff_client()

        page = self.soup(client.get(address))
        (link,) = page.select(f"#einsatz-{row.pk} a.btn")

        parts = urlsplit(link["href"])
        assert parts.path == reverse(CLAIM, args=[row.pk])
        # the line leaves this list with the claim, its gameday stays
        anchor = f"spieltag-{row.gameinfo.gameday_id}"
        assert page.select_one(f"#{anchor}")
        target = f"{address}#{anchor}"
        assert parse_qs(parts.query) == {"next": [target]}
        form = self.soup(client.get(link["href"]))
        assert form.select_one("input[name=next]")["value"] == target
        response = client.post(parts.path, {"official_id": self.kim.pk, "next": target})
        assert response.url == target

    # query-assertion-exempt: links; the query counts are in TestPages
    def test_staff_change_and_clear_an_assignment(self):
        row = GameOfficial.objects.get(official=self.alex)

        page = self.soup(self.staff_client().get(URL))

        change, clear = page.select(f"#einsatz-{row.pk} a.btn")
        assert self.text(change) == "Ändern : Referee, Alex Berger"
        assert self.text(clear) == "Zuordnung aufheben : Referee, Alex Berger"
        for link in (change, clear):
            assert unquote(link["href"]).endswith(f"?next={URL}#einsatz-{row.pk}")

    # query-assertion-exempt: links; the query counts are in TestPages
    def test_a_narrowed_list_leads_back_to_the_gameday(self):
        row = GameOfficial.objects.get(official=self.alex)
        staff, official = self.staff_client(), self.moodle_client(self.alex)
        team = f"/officials/team/{self.falcons.pk}/gamelist/{YEAR}/"
        open_row = GameOfficial.objects.get(name="Alex Berger")

        for client, url, pk in (
            (staff, f"{URL}?q=Alex", row.pk),
            (staff, team, row.pk),
            (official, f"{URL}?mine=1", open_row.pk),
        ):
            link = self.soup(client.get(url)).select(f"#einsatz-{pk} a.btn")[-1]
            target = parse_qs(urlsplit(link["href"]).query)["next"][0]
            assert target == f"{url}#spieltag-{row.gameinfo.gameday_id}"

    # query-assertion-exempt: markup; the query counts are in TestPages
    def test_ones_own_rows_say_so_in_words(self):
        page = self.soup(self.moodle_client(self.alex).get(URL))

        marked = {
            self.text(row.select_one(".duty__position")): self.text(
                row.select_one(".badge")
            )
            for row in page.select(".duty--own")
        }
        assert marked == {
            "Referee": "Dein Einsatz",
            "Down Judge": "Vielleicht dein Einsatz",
        }
        assert len(page.select(".duty .badge")) == 2


class TestSearch(DutyListBase):
    def setUp(self):
        super().setUp()
        final = self.gameday(TODAY - timedelta(days=1), "Final 100% Bowl")
        self.game(
            final,
            ("Referee", self.alex, "Typed Name"),
            ("Down Judge", None, "Robin Vogel"),
        )
        rhinos = TeamFactory(name="rhinos", description="Köln Rhinos")
        self.game(
            self.gameday(TODAY - timedelta(days=2), "Halle"),
            ("Side Judge", self.kim, "x"),
            teams=(rhinos, None),
        )

    # query-assertion-exempt: which rows match; the query counts are in TestPages
    def test_every_field_is_searched(self):
        staff = self.staff_client()

        final = ["Down Judge", "Referee"]
        for query, rows in {
            "alex": ["Referee"],
            "Alex Berger": ["Referee"],
            "  alex   berger ": ["Referee"],
            "Berger, Alex": ["Referee"],
            "berg al": ["Referee"],
            "Vogel Robin": ["Down Judge"],
            "Alex Vogel": [],  # two people
            ", ,": [],
            "vogel": ["Down Judge"],
            "halle": ["Side Judge"],
            "100%": final,
            "rhinos": ["Side Judge"],  # plays
            "walldorf": final,  # plays, and Alex is from there
            "crew team": ["Down Judge", "Referee", "Side Judge"],
            "bonn eagles": ["Down Judge", "Referee", "Side Judge"],
            "Typed Name": [],  # not on the page: Alex is assigned
            "%%": [],
            "__": [],
            "<script>": [],
        }.items():
            assert self.shown(staff, q=query) == rows, query

    # query-assertion-exempt: markup; the query counts are in TestPages
    def test_the_page_says_what_was_found_and_how_to_leave(self):
        page = self.soup(self.staff_client().get(f"{URL}?open=1&q=final"))

        assert self.text(page.select_one("[role=status]")) == "Treffer für „final“: 1"
        (clear,) = page.select(".duty-search__result a")
        assert clear["href"] == f"{URL}?open=1"
        form = page.select_one("main form")
        assert (form["method"], form["action"]) == ("get", URL)
        assert {field["name"]: field["value"] for field in form.select("input")} == {
            "q": "final",
            "open": "1",
        }

    # query-assertion-exempt: markup; the query counts are in TestPages
    def test_nothing_found_says_so_without_running_the_text(self):
        response = self.staff_client().get(URL, {"q": "<b>nix</b>"})

        assert "<b>nix" not in response.content.decode()
        empty = self.text(self.soup(response).select_one(".duty-empty"))
        assert empty == "Keine Einsätze gefunden."

    # query-assertion-exempt: markup; the query counts are in TestPages
    def test_no_duties_at_all(self):
        page = self.soup(Client().get("/officials/einsaetze/2001/"))

        empty = self.text(page.select_one(".duty-empty"))
        assert empty == "Hier gibt es noch keine Einsätze."
        assert not page.select(".duty-gameday")

    # query-assertion-exempt: markup; the query counts are in TestPages
    def test_one_character_is_not_searched(self):
        response = self.staff_client().get(URL, {"q": " z "})

        assert len(response.context["object_list"]) == 3
        status = self.text(self.soup(response).select_one("[role=status]"))
        assert status == "Gib mindestens 2 Zeichen ein."

    def test_the_term_is_trimmed_and_bounded(self):
        assert search_term(None) == ""
        assert search_term("  a \n b ") == "a b"
        assert len(search_term("x" * 5000)) == 60


class TestSearchKeepsNamesMasked(DutyListBase):
    """A hit on a masked name would tell whose name it is."""

    def setUp(self):
        super().setUp()
        self.game(
            self.gameday(TODAY - timedelta(days=1), "Final"),
            ("Referee", self.alex, "x"),
            ("Down Judge", self.kim, "x"),
            ("Side Judge", None, "Kim Lange"),
        )

    # query-assertion-exempt: which rows match; the query counts are in TestPages
    def test_a_guest_cannot_find_a_name(self):
        for query in ("Alex", "Berger", "Kim Lange", "ange"):
            response = Client().get(URL, {"q": query})
            assert response.context["object_list"] == [], query
            assert response.context["open_count"] == 0
            assert "Gekürzte Namen" in response.content.decode()
        assert len(Client().get(URL, {"q": "Final"}).context["object_list"]) == 3

    # query-assertion-exempt: which rows match; the query counts are in TestPages
    def test_an_official_finds_only_the_own_name(self):
        client = self.moodle_client(self.kim)

        assert self.shown(client, q="Kim Lange") == ["Down Judge"]
        assert self.shown(client, q="Alex") == []

    # query-assertion-exempt: which rows match; the query counts are in TestPages
    def test_a_masked_name_keeps_its_team_to_itself(self):
        # nobody from here plays or officiates: only the person carries the team
        self.alex.team = TeamFactory(name="rhinos", description="Köln Rhinos")
        self.alex.save()

        def seen(client):
            page = self.soup(client.get(URL))
            teams = [self.text(name) for name in page.select(".duty__team")]
            assert self.text(page.select_one(".duty-game__meta a")) == "Crew Team"
            return teams, self.shown(client, q="Rhinos")

        assert seen(Client()) == ([], [])
        assert seen(self.moodle_client(self.kim)) == (["Bonn Eagles"], [])
        assert seen(self.moodle_client(self.alex)) == (["Köln Rhinos"], ["Referee"])
        assert seen(self.staff_client()) == (
            ["Köln Rhinos", "Bonn Eagles"],
            ["Referee"],
        )

    # query-assertion-exempt: which rows match; the query counts are in TestPages
    def test_a_team_account_finds_the_names_it_reads(self):
        client = Client()
        client.force_login(User.objects.create_user("falcons"))

        assert self.shown(client, q="Alex") == ["Referee"]
        assert self.shown(client, q="Kim Lange") == []

    # query-assertion-exempt: which rows match; the query counts are in TestPages
    def test_the_rollout_decides_as_it_does_for_the_shown_name(self):
        world = World()
        for game in (world.g1, world.g_b):
            GameOfficial.objects.create(
                gameinfo=game, name="Maxi Muster", position=f"in {game.gameday.league}"
            )
        admin = world.user_with("la_a", preset="LEAGUE_ADMIN", league=world.a).user
        url = f"/officials/einsaetze/{world.date.year}/?q=Maxi"
        client = Client()
        client.force_login(admin)

        assert client.get(url).context["object_list"] == []
        set_rollout(league="all", area="officials", mode=ON)
        (row,) = client.get(url).context["object_list"]
        assert (row["name"], row["position"]) == ("Maxi Muster ?", f"in {world.a}")


class TestPublicCache(DutyListBase):
    def setUp(self):
        super().setUp()
        self.game(self.gameday(TODAY, "Final"), ("Referee", None, "x"))

    def queries(self, query, count):
        pin_request_path_caches()
        with self.assertNumQueries(count, msg=query):
            return Client().get(URL + query)

    def test_plain_pages_come_from_the_cache(self):
        self.queries("?page=1", 5)
        self.queries("?page=1", 0)

    def test_a_page_is_stored_for_five_minutes_and_not_past_midnight(self):
        zone = timezone.get_current_timezone()
        for number, (hour, minute, seconds) in enumerate(
            ((12, 0, 300), (23, 54, 300), (23, 59, 60)), start=1
        ):
            now = datetime(YEAR, 6, 15, hour, minute, tzinfo=zone)
            with mock.patch(
                "officials.duty_views.timezone.localtime", return_value=now
            ):
                response = self.queries(f"?page={number}", 5)
            assert response["Cache-Control"] == f"max-age={seconds}", now

    def test_a_search_is_never_stored(self):
        with mock.patch("officials.duty_views.cache_page") as cache_page:
            self.queries("?q=Final", 5)
            self.queries("?q=", 5)
            self.queries("?q=Final&page=1", 5)
        cache_page.assert_not_called()

    def test_the_next_day_groups_anew(self):
        assert self.queries("", 5).context["sections"][0]["upcoming"] is True
        with mock.patch(
            "officials.duty_views.timezone.localdate",
            return_value=TODAY + timedelta(days=1),
        ):
            response = self.queries("", 5)
        assert response.context["sections"][0]["upcoming"] is False


@pytest.mark.parametrize(
    "query, stored",
    [
        ("", True),
        ("page=1", True),
        ("page=99&open=1&mine=1", True),
        ("page=100", False),
        ("page=01", False),
        ("page=1&page=2", False),
        ("open=2", False),
        ("q=", False),
        ("utm_source=x", False),
    ],
)
def test_only_a_bounded_set_of_addresses_is_stored(query, stored):
    assert _may_cache_list(QueryDict(query)) is stored


@pytest.mark.django_db
@pytest.mark.query_assertion_exempt("static text, no rows")
def test_the_question_mark_is_explained_in_a_foldout(client):
    page = BeautifulSoup(client.get(URL).content.decode(), "html.parser")

    details = page.select_one("main details")
    assert "open" not in details.attrs
    assert details.summary.get_text(strip=True) == "Was bedeutet das Fragezeichen?"
    assert re.search(r"werden\s+nicht gezählt", details.get_text())
    link = page.select_one('main a[href="/help/manage-duties/"]')
    assert link and not link.find_parent("details")
