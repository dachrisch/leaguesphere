"""The two views of the gameday list, its today block, leagues and pages."""

import datetime
import re
from unittest.mock import patch

from django.core.cache import cache, caches
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.html import strip_tags

from gamedays.constants import (
    LEAGUE_GAMEDAY_CREATE_CHOOSER,
    LEAGUE_GAMEDAY_DETAIL,
    LEAGUE_GAMEDAY_LIST,
    LEAGUE_GAMEDAY_LIST_AND_YEAR,
    LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
    LEAGUE_SEASON_LIST,
)
from gamedays.models import Gameday
from gamedays.service.gameday_list import split_days
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    LeagueFactory,
    SeasonFactory,
    UserFactory,
)

YEAR = 2026
TODAY = datetime.date(YEAR, 12, 24)


class SplitDaysTest(SimpleTestCase):
    def _days(self, *counts):
        return [(datetime.date(2026, 5, 30 - i), n) for i, n in enumerate(counts)]

    def test_a_day_is_never_torn_apart(self):
        days = self._days(2, 2, 2, 1)
        dates = [date for date, _ in days]

        assert split_days(days, 3) == [dates[:1], dates[1:2], dates[2:]]

    def test_a_day_larger_than_a_page_gets_a_page_of_its_own(self):
        days = self._days(5, 1)
        dates = [date for date, _ in days]

        assert split_days(days, 3) == [dates[:1], dates[1:]]

    def test_no_days_are_no_pages(self):
        assert split_days([], 3) == []


@override_settings(LIVETICKER_V2_ENABLED=True, TIME_ZONE="Europe/Berlin")
class GamedayListViewsTestBase(TestCase):
    today = TODAY

    def setUp(self):
        now = timezone.make_aware(
            datetime.datetime.combine(self.today, datetime.time(7, 0))
        )
        patcher = patch("django.utils.timezone.now", return_value=now)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.season = SeasonFactory(name=str(YEAR))
        self.league = LeagueFactory(name="North League")

    def _gameday(self, date, name, **kwargs):
        kwargs.setdefault("league", self.league)
        return GamedayFactory(date=date, name=name, season=self.season, **kwargs)

    def _url(self, season=None):
        if season is None:
            return reverse(LEAGUE_GAMEDAY_LIST)
        return reverse(LEAGUE_GAMEDAY_LIST_AND_YEAR, kwargs={"season": season})

    def _get(self, query="", season=None, queries=8, language="de"):
        cache.clear()
        caches["snapshot"].clear()
        with translation.override(language), self.assertNumQueries(queries):
            return self.client.get(
                self._url(season) + query, HTTP_ACCEPT_LANGUAGE=language
            )

    def _names(self, response):
        return [gameday.name for gameday in response.context["gamedays"]]

    def _body(self, response):
        return response.content.decode().split("</header>", 1)[-1]

    def _text(self, response):
        return " ".join(strip_tags(self._body(response)).split())

    def _active_tab(self, response):
        return re.findall(
            r'<a class="gameday-tabs__link" href="([^"]*)"\s+aria-current="page"',
            self._body(response),
        )


class UpcomingAndPastTest(GamedayListViewsTestBase):
    def setUp(self):
        super().setUp()
        day = datetime.date
        self._gameday(day(YEAR - 1, 9, 1), "Last Season")
        self._gameday(day(YEAR, 3, 1), "March")
        self._gameday(day(YEAR, 12, 23), "Yesterday")
        self._gameday(day(YEAR, 12, 24), "Today")
        self._gameday(day(YEAR, 12, 31), "New Year's Eve")
        self._gameday(day(YEAR + 1, 3, 6), "Next Season")

    def test_upcoming_is_the_default_and_goes_on_into_the_next_year(self):
        response = self._get()

        assert self._names(response) == ["Today", "New Year's Eve", "Next Season"]
        assert self._active_tab(response) == [self._url()]
        text = self._text(response)
        # Only a day outside the selected season names its year.
        assert "Donnerstag, 31. Dezember " in text
        assert "Donnerstag, 31. Dezember 2026" not in text
        assert "Samstag, 6. März 2027" in text

    def test_past_is_newest_first_over_all_seasons(self):
        response = self._get("?view=past")

        assert self._names(response) == ["Yesterday", "March", "Last Season"]
        assert self._active_tab(response) == [f"{self._url()}?view=past"]
        assert response.context["selected_season"] == YEAR

    def test_a_season_in_the_url_bounds_both_views(self):
        upcoming = self._get(season=YEAR)
        past = self._get("?view=past", season=YEAR)

        assert self._names(upcoming) == ["Today", "New Year's Eve"]
        assert self._active_tab(upcoming) == [self._url(YEAR)]
        assert self._names(past) == ["Yesterday", "March"]
        assert self._active_tab(past) == [f"{self._url(YEAR)}?view=past"]

    def test_a_past_season_opens_on_its_past_gamedays(self):
        response = self._get(season=YEAR - 1)

        assert self._names(response) == ["Last Season"]
        assert self._active_tab(response) == [self._url(YEAR - 1)]
        # The plain URL is the past view here, so the other tab asks by name.
        self.assertContains(response, f'href="{self._url(YEAR - 1)}?view=upcoming"')

    def test_the_upcoming_view_of_a_past_season_can_be_asked_for(self):
        response = self._get("?view=upcoming", season=YEAR - 1, queries=9)

        assert self._active_tab(response) == [f"{self._url(YEAR - 1)}?view=upcoming"]
        assert "Keine weiteren Spieltage in dieser Saison." in self._text(response)

    def test_a_coming_season_opens_on_upcoming_and_has_no_past(self):
        upcoming = self._get(season=YEAR + 1)
        past = self._get("?view=past", season=YEAR + 1, queries=7)

        assert self._names(upcoming) == ["Next Season"]
        assert self._names(past) == []
        assert "Noch keine Spieltage." in self._text(past)

    def test_an_unknown_view_is_the_default_one(self):
        assert self._names(self._get("?view=nonsense"))[0] == "Today"

    def test_the_old_link_to_all_games_shows_the_whole_season_ascending(self):
        response = self._get("?showAllGames=true", queries=7)

        assert self._names(response) == [
            "March",
            "Yesterday",
            "Today",
            "New Year's Eve",
        ]
        assert self._active_tab(response) == []
        assert "showAllGames" not in self._body(response)

    def test_drafts_stay_hidden_in_both_views(self):
        for date in (datetime.date(YEAR, 12, 1), datetime.date(YEAR, 12, 30)):
            self._gameday(date, "Hidden Day", status=Gameday.STATUS_DRAFT)

        assert "Hidden Day" not in self._names(self._get())
        assert "Hidden Day" not in self._names(self._get("?view=past"))


class NewYearTest(GamedayListViewsTestBase):
    today = datetime.date(YEAR + 1, 1, 2)

    def test_past_names_the_season_of_its_newest_gameday(self):
        self._gameday(datetime.date(YEAR, 12, 27), "Finals")
        self._gameday(datetime.date(YEAR + 1, 5, 8), "Opening")

        upcoming = self._get()
        past = self._get("?view=past")

        assert upcoming.context["selected_season"] == YEAR + 1
        assert past.context["selected_season"] == YEAR
        assert self._names(past) == ["Finals"]


class NothingUpcomingTest(GamedayListViewsTestBase):
    def test_it_says_so_and_shows_the_latest_ten_past_gamedays(self):
        for month in range(1, 13):
            self._gameday(datetime.date(YEAR, month, 5), f"Month {month}")

        response = self._get(queries=9)

        assert self._names(response) == [f"Month {m}" for m in range(12, 2, -1)]
        text = self._text(response)
        assert "Zurzeit sind keine weiteren Spieltage geplant." in text
        assert text.index("Vergangene Spieltage") < text.index("Month 12")
        self.assertContains(response, f'href="{self._url()}?view=past"', count=2)

    def test_it_fills_up_with_whole_days(self):
        for month, count in ((9, 4), (8, 5), (7, 3), (6, 1)):
            for number in range(count):
                self._gameday(datetime.date(YEAR, month, 5), f"{month}-{number}")

        response = self._get(queries=9)

        # Nine are not ten yet, and the third day comes whole.
        assert len(self._names(response)) == 12
        assert self._names(response)[-3:] == ["7-0", "7-1", "7-2"]

    def test_the_fallback_stays_in_the_season_of_the_url(self):
        self._gameday(datetime.date(YEAR - 1, 9, 1), "Last Season")
        self._gameday(datetime.date(YEAR, 9, 1), "September")

        response = self._get(season=YEAR, queries=9)

        assert self._names(response) == ["September"]
        assert "Keine weiteren Spieltage in dieser Saison." in self._text(response)

    def test_without_any_gameday_there_is_one_sentence_only(self):
        response = self._get(queries=8)

        text = self._text(response)
        assert "Noch keine Spieltage." in text
        assert "Zurzeit" not in text
        assert "Vergangene Spieltage" not in text


class TodayBlockTest(GamedayListViewsTestBase):
    def _block(self, response):
        match = re.search(
            r'<section class="[^"]*gameday-today[^"]*".*?</section>',
            self._body(response),
            re.S,
        )
        return match and " ".join(strip_tags(match.group(0)).split())

    def test_it_names_what_is_on_today_by_start_time(self):
        first = self._gameday(
            TODAY, "Zonal Final", address="Stadion", start=datetime.time(8, 45)
        )
        GameinfoFactory(gameday=first, status="1. Halbzeit")
        self._gameday(TODAY, "Final", address="", start=datetime.time(9, 0))
        self._gameday(datetime.date(YEAR, 12, 31), "Later")

        response = self._get()

        assert self._block(response) == (
            "Heute, 24. Dezember 2 Spieltage "
            "Zonal Final LIVE North League Start 08:45 Stadion 1 Spiel "
            "Final North League Start 09:00 0 Spiele"
        )
        self.assertContains(response, reverse(LEAGUE_GAMEDAY_DETAIL, args=[first.pk]))

    def test_there_is_none_on_a_day_without_gamedays(self):
        self._gameday(datetime.date(YEAR, 12, 31), "Later")

        assert self._block(self._get()) is None


class LeaguesTest(GamedayListViewsTestBase):
    def _league_url(self, season, league):
        return reverse(
            LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
            kwargs={"season": season, "league": league},
        )

    def test_each_league_links_to_its_first_season_from_the_selected_one(self):
        south = LeagueFactory(name="South League")
        self._gameday(datetime.date(YEAR - 1, 5, 1), "Old", league=south)
        self._gameday(datetime.date(YEAR, 5, 1), "Past")
        self._gameday(datetime.date(YEAR, 12, 30), "Coming")
        self._gameday(datetime.date(YEAR + 1, 5, 1), "Next North")
        self._gameday(datetime.date(YEAR + 1, 5, 1), "Next South", league=south)

        leagues = self._get().context["leagues"]
        in_season = self._get(season=YEAR).context["leagues"]

        assert [(e.name, e.season, e.gameday_count) for e in leagues] == [
            ("North League", YEAR, 2),
            ("South League", YEAR + 1, 1),
        ]
        assert [e.name for e in in_season] == ["North League"]

    def test_every_league_of_the_list_is_offered(self):
        """Also those of an older season than the selected one."""
        south = LeagueFactory(name="South League")
        self._gameday(datetime.date(YEAR - 2, 5, 1), "Oldest", league=south)
        self._gameday(datetime.date(YEAR, 5, 1), "Newest")

        for query, queries in (("", 9), ("?view=past", 8)):
            response = self._get(query, queries=queries)

            assert self._names(response) == ["Newest", "Oldest"]
            leagues = response.context["leagues"]
            assert [(e.name, e.season) for e in leagues] == [
                ("North League", YEAR),
                ("South League", YEAR - 2),
            ]

    def test_the_count_names_its_season(self):
        self._gameday(TODAY, "Today")
        self._gameday(datetime.date(YEAR, 5, 1), "Past")

        assert f"North League Saison {YEAR}: 2 Spieltage" in self._text(self._get())

    def test_the_first_season_to_come_is_selected_after_a_gap(self):
        south = LeagueFactory(name="South League")
        self._gameday(datetime.date(YEAR - 1, 5, 1), "Old")
        self._gameday(datetime.date(YEAR + 1, 5, 1), "Next")
        self._gameday(datetime.date(YEAR + 3, 5, 1), "Far", league=south)

        response = self._get()

        assert response.context["selected_season"] == YEAR + 1
        assert self._names(response) == ["Next", "Far"]
        assert [(e.name, e.season) for e in response.context["leagues"]] == [
            ("North League", YEAR + 1),
            ("South League", YEAR + 3),
        ]

    def test_the_links_work_without_a_script(self):
        self._gameday(TODAY, "Today")

        response = self._get()

        body = self._body(response)
        # Once in the phone's <details>, once in the side column.
        assert body.count(f'href="{self._league_url(YEAR, "North League")}"') == 2
        assert re.search(r"<details[^>]*>\s*<summary", body)
        noscript = re.search(r"<noscript>.*?</noscript>", body, re.S).group(0)
        assert f'href="{self._url(YEAR)}"' in noscript

    def test_no_leagues_no_filter(self):
        body = self._body(self._get(queries=8))

        assert "<details" not in body
        assert "<aside" not in body


class ActionsTest(GamedayListViewsTestBase):
    def test_only_who_may_create_gets_the_orange_button(self):
        self._gameday(TODAY, "Today")
        create = f'href="{reverse(LEAGUE_GAMEDAY_CREATE_CHOOSER)}"'
        seasons = f'href="{reverse(LEAGUE_SEASON_LIST)}"'

        visitor = self._body(self._get())
        self.client.force_login(UserFactory(username="fan", is_staff=False))
        user = self._body(self._get(queries=11))
        self.client.force_login(UserFactory(username="staff", is_staff=True))
        staff = self._body(self._get(queries=11))

        for body in (visitor, user):
            assert create not in body
            assert seasons not in body
        assert re.search(rf'<a class="btn btn-primary" {create}>', staff)
        assert re.search(rf'<a class="btn btn-outline-secondary" {seasons}', staff)


class PagesTest(GamedayListViewsTestBase):
    """Forty past days with two gamedays each: 15 days fill a page of 30."""

    def setUp(self):
        super().setUp()
        for day in range(1, 41):
            for name in ("A", "B"):
                self._gameday(TODAY - datetime.timedelta(days=day), f"{name}{day}")

    def _page(self, number, season=None):
        return self._get(f"?view=past&page={number}", season=season)

    def test_pages_hold_thirty_gamedays_and_link_to_their_neighbours(self):
        first, second, last = (self._page(number) for number in (1, 2, 3))

        assert [len(self._names(p)) for p in (first, second, last)] == [30, 30, 20]
        assert self._names(second)[:2] == ["A16", "B16"]
        url = f"{self._url()}?view=past"
        for page, newer, older in (
            (first, [], [f"{url}&amp;page=2"]),
            (second, [url], [f"{url}&amp;page=3"]),
            (last, [f"{url}&amp;page=2"], []),
        ):
            body = self._body(page)
            assert re.findall(r'href="([^"]*)" rel="prev"', body) == newer
            assert re.findall(r'href="([^"]*)" rel="next"', body) == older
        assert "Neuere Seite 2 von 3 Ältere" in self._text(second)

    def test_a_page_number_nobody_offers_lands_on_a_real_page(self):
        assert self._names(self._page("nonsense")) == self._names(self._page(1))
        assert self._names(self._page(-4)) == self._names(self._page(1))
        assert self._names(self._page(99)) == self._names(self._page(3))

    def test_the_season_of_the_url_stays_in_the_page_links(self):
        self.assertContains(
            self._page(1, season=YEAR),
            f'href="{self._url(YEAR)}?view=past&amp;page=2" rel="next"',
        )

    def test_a_single_page_has_no_pager(self):
        Gameday.objects.filter(date__lt=TODAY - datetime.timedelta(days=5)).delete()

        with self.assertNumQueries(8):
            page = self._page(1)

        assert "Seite 1" not in self._text(page)

    def test_the_query_count_does_not_depend_on_the_rows(self):
        with self.assertNumQueries(8):
            self._page(1)
        Gameday.objects.exclude(date=TODAY - datetime.timedelta(days=1)).delete()

        with self.assertNumQueries(8):
            page = self._page(1)

        assert len(self._names(page)) == 2


class UpcomingPagesTest(GamedayListViewsTestBase):
    """Two gamedays today, then forty days with two each: 82 gamedays."""

    def setUp(self):
        super().setUp()
        for day in range(0, 41):
            for name in ("A", "B"):
                self._gameday(TODAY + datetime.timedelta(days=day), f"{name}{day}")

    def _page(self, number):
        return self._get(f"?page={number}")

    def test_today_stands_on_page_one_beside_its_thirty_gamedays(self):
        first, second, last = (self._page(number) for number in (1, 2, 3))

        assert [len(self._names(p)) for p in (first, second, last)] == [32, 30, 20]
        assert self._names(first)[:3] == ["A0", "B0", "A1"]
        assert self._names(second)[:2] == ["A16", "B16"]
        assert "Heute, 24. Dezember" in self._text(first)
        assert "Heute, 24. Dezember" not in self._text(second)

    def test_the_pager_links_to_earlier_and_later_gamedays(self):
        second = self._page(2)

        assert "Frühere Seite 2 von 3 Spätere" in self._text(second)
        self.assertContains(second, f'href="{self._url()}" rel="prev"')
        self.assertContains(second, f'href="{self._url()}?page=3" rel="next"')

    def test_only_gamedays_today_are_one_page(self):
        Gameday.objects.exclude(date=TODAY).delete()

        with self.assertNumQueries(8):
            response = self._page(1)

        assert self._names(response) == ["A0", "B0"]
        assert "Seite 1" not in self._text(response)

    def test_without_gamedays_today_page_one_starts_with_the_next_ones(self):
        Gameday.objects.filter(date=TODAY).delete()

        with self.assertNumQueries(8):
            response = self._page(1)

        assert len(self._names(response)) == 30
        assert "Heute," not in self._text(response)


class SearchEngineTest(GamedayListViewsTestBase):
    def setUp(self):
        super().setUp()
        for day in range(-20, 21):
            for name in ("A", "B"):
                self._gameday(TODAY + datetime.timedelta(days=day), f"{name}{day}")
        self._gameday(datetime.date(YEAR - 1, 5, 1), "Last Season")

    def _head(self, response):
        head = response.content.decode().split("</head>", 1)[0]
        canonical = re.findall(r'<link rel="canonical" href="([^"]*)">', head)
        og_url = re.findall(r'<meta property="og:url" content="([^"]*)">', head)
        title = re.findall(r'<meta property="og:title" content="([^"]*)">', head)
        assert canonical == og_url
        base = "http://testserver"
        return (
            canonical[0].removeprefix(base).replace("&amp;", "&"),
            title[0],
            '<meta name="robots" content="noindex,follow">' in head,
        )

    def test_each_view_has_one_address_and_a_title(self):
        root, year = self._url(), self._url(YEAR)
        old = self._url(YEAR - 1)
        upcoming, past = "Kommende Spieltage", "Vergangene Spieltage"
        cases = (
            # season, query, queries, address, title, noindex
            (None, "", 8, root, f"LeagueSphere: {upcoming}", False),
            (
                None,
                "?view=upcoming&page=1",
                8,
                root,
                f"LeagueSphere: {upcoming}",
                False,
            ),
            (None, "?isExtern=1", 8, root, f"LeagueSphere: {upcoming}", False),
            (None, "?page=2", 8, f"{root}?page=2", f"LeagueSphere: {upcoming}", True),
            (None, "?page=99", 8, f"{root}?page=2", f"LeagueSphere: {upcoming}", True),
            (
                None,
                "?view=past",
                8,
                f"{root}?view=past",
                f"LeagueSphere: {past}",
                False,
            ),
            (
                None,
                "?view=past&page=2",
                8,
                f"{root}?view=past&page=2",
                f"LeagueSphere: {past}",
                True,
            ),
            (YEAR, "", 8, year, f"LeagueSphere {YEAR}: {upcoming}", False),
            (YEAR - 1, "", 8, old, f"LeagueSphere {YEAR - 1}: {past}", False),
            (YEAR - 1, "?view=past", 8, old, f"LeagueSphere {YEAR - 1}: {past}", False),
            (
                YEAR,
                "?showAllGames=true",
                7,
                f"{year}?showAllGames=true",
                f"LeagueSphere {YEAR} Spieltage",
                False,
            ),
        )
        for season, query, queries, address, title, noindex in cases:
            with self.subTest(season=season, query=query):
                response = self._get(query, season=season, queries=queries)

                assert self._head(response) == (address, title, noindex)


class EmbedTest(GamedayListViewsTestBase):
    def test_the_links_of_the_page_stay_in_the_embed(self):
        for day in range(-40, 41):
            self._gameday(TODAY + datetime.timedelta(days=day), f"Day {day}")
        league = reverse(
            LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
            kwargs={"season": YEAR, "league": "North League"},
        )
        root = self._url()

        upcoming = self._body(self._get("?isExtern=1"))
        past = self._body(self._get("?view=past&isExtern=1"))

        for body in (upcoming, past):
            for url, count in ((self._url(YEAR), 2), (league, 2)):
                assert body.count(f'href="{url}?isExtern=1"') == count
                assert f'href="{url}"' not in body
            assert f'href="{root}?view=past&amp;isExtern=1"' in body
        assert f'href="{root}?page=2&amp;isExtern=1" rel="next"' in upcoming
        assert f'href="{root}?view=past&amp;page=2&amp;isExtern=1" rel="next"' in past
        # Bootstrap alone marks the tab: the theme and the page css are missing.
        active = 'class="gameday-tabs__link btn btn-outline-primary active"'
        assert f'{active} href="{root}?isExtern=1"' in upcoming
        assert f'{active} href="{root}?view=past&amp;isExtern=1"' in past
        assert "gameday_list.css" not in upcoming

    def test_other_pages_do_not_mention_the_embed(self):
        self._gameday(TODAY, "Today")

        assert "isExtern" not in self._body(self._get())
