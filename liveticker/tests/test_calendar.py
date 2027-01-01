"""F3 calendar feeds: the ICS generator and the public team/league routes."""

import datetime as dt
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from core.url_service import UrlService
from gamedays.models import Gameinfo, Gameday, GamedayNotice
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    LeagueFactory,
    TeamFactory,
)
from liveticker.constants import (
    LIVETICKER_CALENDAR_GAMEDAY,
    LIVETICKER_CALENDAR_LEAGUE,
    LIVETICKER_CALENDAR_TEAM,
    LIVETICKER_V2_GAME,
)
from gamedays.constants import LEAGUE_GAMEDAY_DETAIL
from liveticker.service import calendar
from liveticker.views import LIVETICKER_V2_SCOPE

BERLIN = ZoneInfo("Europe/Berlin")


def game_event(**overrides):
    values = {
        "gameday_id": 7,
        "game_id": 42,
        "date": dt.date(2026, 7, 1),
        "start": dt.time(18, 0),
        "home": "BBS",
        "away": "VAN",
        "location": "Sportpark, Musterweg 1",
        "url": "https://leaguesphere.app/liveticker/v2/gameday/7/game/42/",
        "gameday_url": "https://leaguesphere.app/gamedays/gameday/7/",
    }
    values.update(overrides)
    return calendar.CalendarGame(**values)


def unfold(body):
    """The logical content lines of a folded ICS body."""
    lines = body.split("\r\n")
    logical = []
    for line in lines:
        if line.startswith(" ") and logical:
            logical[-1] += line[1:]
        else:
            logical.append(line)
    return logical


class TestIcsGenerator:
    def test_kickoff_is_berlin_wall_clock_in_utc_summer_and_winter(self):
        summer = game_event(date=dt.date(2026, 7, 1), start=dt.time(18, 0))
        winter = game_event(date=dt.date(2026, 1, 15), start=dt.time(18, 0))

        assert calendar.kickoff(summer) == dt.datetime(
            2026, 7, 1, 16, 0, tzinfo=dt.timezone.utc
        )
        assert calendar.kickoff(winter) == dt.datetime(
            2026, 1, 15, 17, 0, tzinfo=dt.timezone.utc
        )

    def test_a_dst_ambiguous_kickoff_takes_the_first_occurrence(self):
        # 02:30 exists twice on 2026-10-25; fold=0 is the CEST reading.
        ambiguous = game_event(date=dt.date(2026, 10, 25), start=dt.time(2, 30))

        assert calendar.kickoff(ambiguous) == dt.datetime(
            2026, 10, 25, 0, 30, tzinfo=dt.timezone.utc
        )

    def test_dtend_is_exclusive_and_derived_from_the_sport_periods(self):
        minutes = calendar.game_minutes()
        assert minutes == 42  # 2 x 20 min + 2 min intermission, from the sport JSON

        body = calendar.build_calendar([game_event()], calname="Test")
        start = dt.datetime(2026, 7, 1, 16, 0, tzinfo=dt.timezone.utc)
        end = dt.datetime(2026, 7, 1, 16, 42, tzinfo=dt.timezone.utc)

        assert f"DTSTART:{calendar.format_utc(start)}" in body
        assert f"DTEND:{calendar.format_utc(end)}" in body

    def test_a_missing_period_config_falls_back_to_sixty_minutes(self, monkeypatch):
        monkeypatch.setattr(calendar, "load_rules", lambda: {})

        assert calendar.game_minutes() == calendar.DEFAULT_GAME_MINUTES == 60

    def test_uid_is_stable_across_reschedules(self):
        first = game_event(date=dt.date(2026, 7, 1), start=dt.time(18, 0))
        moved = game_event(date=dt.date(2026, 7, 2), start=dt.time(11, 30))

        first_body = calendar.build_calendar([first], calname="Test")
        moved_body = calendar.build_calendar([moved], calname="Test")

        uid = "UID:ls-gameday-7-game-42@leaguesphere"
        assert uid in first_body
        assert uid in moved_body

    def test_text_values_are_escaped(self):
        assert calendar.escape_text("A, B; C\\D\nE") == "A\\, B\\; C\\\\D\\nE"

        body = calendar.build_calendar(
            [game_event(home="Heim, Team", away="Gast; Team")], calname="Test"
        )
        assert "SUMMARY:Heim\\, Team – Gast\\; Team" in unfold(body)

    def test_long_lines_fold_at_75_octets_without_splitting_utf8(self):
        line = "SUMMARY:" + "Ü" * 80  # two bytes per character
        folded = calendar.fold_line(line)

        physical = folded.split("\r\n")
        assert len(physical) > 1
        for part in physical:
            assert len(part.encode("utf-8")) <= 75
        assert "".join([physical[0]] + [part[1:] for part in physical[1:]]) == line

    def test_calendar_header_carries_identity_and_timezone(self):
        body = calendar.build_calendar([], calname="LeagueSphere – Team")

        lines = unfold(body)
        assert lines[0] == "BEGIN:VCALENDAR"
        assert "VERSION:2.0" in lines
        assert any(line.startswith("PRODID:") for line in lines)
        assert "CALSCALE:GREGORIAN" in lines
        assert "X-WR-CALNAME:LeagueSphere – Team" in lines
        assert "X-WR-TIMEZONE:Europe/Berlin" in lines
        assert "BEGIN:VTIMEZONE" in lines
        assert "TZID:Europe/Berlin" in lines
        assert "END:VTIMEZONE" in lines
        assert lines[-2:] == ["END:VCALENDAR", ""]

    def test_an_empty_calendar_is_valid(self):
        body = calendar.build_calendar([], calname="Leer")

        assert "BEGIN:VCALENDAR" in body
        assert "BEGIN:VEVENT" not in body
        assert body.endswith("END:VCALENDAR\r\n")

    def test_an_event_without_a_location_omits_the_property(self):
        body = calendar.build_calendar([game_event(location="")], calname="Test")

        assert "LOCATION:" not in body

    def test_crlf_line_endings_only(self):
        body = calendar.build_calendar([game_event()], calname="Test")

        assert "\n" not in body.replace("\r\n", "")


class CalendarFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.league = LeagueFactory(name="Testliga", slug="testliga")
        cls.other_league = LeagueFactory(name="Andere Liga", slug="andere-liga")
        cls.team = TeamFactory(name="BBS", description="BBS")
        cls.other_team = TeamFactory(name="VAN", description="VAN")
        cls.gameday = GamedayFactory(
            league=cls.league,
            date=dt.date(2026, 7, 1),
            start=dt.time(10, 0),
            address="Sportpark, Musterweg 1",
        )
        cls.game = make_game(cls.gameday, cls.team, cls.other_team)

    def setUp(self):
        # Warm the process-level caches (site menu) so the query counts below
        # depend on the feed alone, not on test order.
        self.client.get(
            reverse(LIVETICKER_CALENDAR_TEAM, kwargs={"team_id": self.team.pk})
        )

    def feed(self, name, **kwargs):
        return self.client.get(reverse(name, kwargs=kwargs))


def make_game(
    gameday,
    home=None,
    away=None,
    scheduled=dt.time(10, 0),
    status=Gameinfo.STATUS_PUBLISHED,
):
    game = GameinfoFactory(gameday=gameday, scheduled=scheduled, status=status)
    GameresultFactory(gameinfo=game, team=home, isHome=True)
    GameresultFactory(gameinfo=game, team=away, isHome=False)
    return game


class TestCalendarRoutes(CalendarFixture):
    def test_team_feed_is_scoped_and_served_as_ics(self):
        url = reverse(LIVETICKER_CALENDAR_TEAM, kwargs={"team_id": self.team.pk})
        with self.assertNumQueries(6):
            response = self.client.get(url)

        assert response.status_code == 200
        assert response["Content-Type"] == "text/calendar; charset=utf-8"
        assert "public" in response["Cache-Control"]
        body = response.content.decode()
        assert "UID:ls-gameday-"
        assert f"-game-{self.game.pk}@leaguesphere" in body
        assert "SUMMARY:BBS – VAN" in body
        assert "LOCATION:Sportpark\\, Musterweg 1" in body

    def test_league_feed_is_scoped_to_the_league(self):
        other_day = GamedayFactory(league=self.other_league, date=dt.date(2026, 7, 2))
        other_game = make_game(other_day, self.team, self.other_team)

        url = reverse(LIVETICKER_CALENDAR_LEAGUE, kwargs={"league_id": self.league.pk})
        with self.assertNumQueries(6):
            response = self.client.get(url)

        body = response.content.decode()
        assert f"game-{self.game.pk}@" in body
        assert f"game-{other_game.pk}@" not in body

    def test_team_feed_only_contains_the_teams_games(self):
        opponent_game = make_game(self.gameday, self.other_team, TeamFactory())

        url = reverse(LIVETICKER_CALENDAR_TEAM, kwargs={"team_id": self.team.pk})
        with self.assertNumQueries(6):
            body = self.client.get(url).content.decode()

        assert f"game-{self.game.pk}@" in body
        assert f"game-{opponent_game.pk}@" not in body

    def test_draft_gameday_and_draft_game_are_absent(self):
        draft_day = GamedayFactory(
            league=self.league,
            date=dt.date(2026, 7, 3),
            status=Gameday.STATUS_DRAFT,
        )
        draft_day_game = make_game(draft_day, self.team, self.other_team)
        draft_game = make_game(
            self.gameday, self.team, self.other_team, status=Gameinfo.STATUS_DRAFT
        )

        url = reverse(LIVETICKER_CALENDAR_TEAM, kwargs={"team_id": self.team.pk})
        with self.assertNumQueries(6):
            body = self.client.get(url).content.decode()

        assert f"game-{self.game.pk}@" in body
        assert f"game-{draft_day_game.pk}@" not in body
        assert f"game-{draft_game.pk}@" not in body

    def test_unassigned_games_are_skipped(self):
        unassigned = make_game(self.gameday, self.team, None)
        placeholder = make_game(self.gameday, None, None)

        url = reverse(LIVETICKER_CALENDAR_TEAM, kwargs={"team_id": self.team.pk})
        with self.assertNumQueries(6):
            body = self.client.get(url).content.decode()

        assert f"game-{unassigned.pk}@" not in body
        assert f"game-{placeholder.pk}@" not in body

    def test_empty_feed_is_valid(self):
        empty_team = TeamFactory(name="Niemand", description="Niemand")

        url = reverse(LIVETICKER_CALENDAR_TEAM, kwargs={"team_id": empty_team.pk})
        with self.assertNumQueries(5):
            response = self.client.get(url)

        assert response.status_code == 200
        body = response.content.decode()
        assert "BEGIN:VCALENDAR" in body
        assert "BEGIN:VEVENT" not in body

    def test_unknown_ids_are_404(self):
        for name, key in (
            (LIVETICKER_CALENDAR_TEAM, "team_id"),
            (LIVETICKER_CALENDAR_LEAGUE, "league_id"),
            (LIVETICKER_CALENDAR_GAMEDAY, "gameday_id"),
        ):
            # The lookup plus the site menu rendered by the 404 page.
            with self.assertNumQueries(2):
                response = self.feed(name, **{key: 999999})
            assert response.status_code == 404

    def test_etag_gives_304_until_the_feed_changes(self):
        url = reverse(LIVETICKER_CALENDAR_TEAM, kwargs={"team_id": self.team.pk})
        with self.assertNumQueries(6):
            first = self.client.get(url)
        etag = first["ETag"]

        with self.assertNumQueries(4):
            unchanged = self.client.get(url, HTTP_IF_NONE_MATCH=etag)
        assert unchanged.status_code == 304

        self.game.scheduled = dt.time(12, 0)
        self.game.save(update_fields=["scheduled"])
        with self.assertNumQueries(6):
            changed = self.client.get(url, HTTP_IF_NONE_MATCH=etag)
        assert changed.status_code == 200
        assert changed["ETag"] != etag
        assert "DTSTART:20260701T100000Z" in changed.content.decode()

    def test_a_team_rename_busts_the_etag(self):
        self.team.is_sg = True
        self.team.club = None
        self.team.save()
        url = reverse(LIVETICKER_CALENDAR_TEAM, kwargs={"team_id": self.team.pk})
        with self.assertNumQueries(6):
            etag = self.client.get(url)["ETag"]

        self.team.description = "BBS Neu"
        self.team.save()

        with self.assertNumQueries(6):
            response = self.client.get(url, HTTP_IF_NONE_MATCH=etag)
        assert response.status_code == 200
        assert "SUMMARY:BBS Neu – VAN" in response.content.decode()

    def test_a_league_rename_busts_the_etag(self):
        url = reverse(LIVETICKER_CALENDAR_LEAGUE, kwargs={"league_id": self.league.pk})
        with self.assertNumQueries(6):
            etag = self.client.get(url)["ETag"]

        self.league.name = "Testliga Neu"
        self.league.save()

        with self.assertNumQueries(6):
            response = self.client.get(url, HTTP_IF_NONE_MATCH=etag)

        assert response.status_code == 200
        assert "X-WR-CALNAME:LeagueSphere – Testliga Neu" in unfold(
            response.content.decode()
        )

    def test_a_rename_of_a_team_without_games_busts_the_etag(self):
        empty_team = TeamFactory(name="Niemand", description="Niemand", is_sg=True)
        url = reverse(LIVETICKER_CALENDAR_TEAM, kwargs={"team_id": empty_team.pk})
        with self.assertNumQueries(5):
            etag = self.client.get(url)["ETag"]

        empty_team.description = "Jemand"
        empty_team.save()

        with self.assertNumQueries(5):
            response = self.client.get(url, HTTP_IF_NONE_MATCH=etag)

        assert response.status_code == 200
        assert "X-WR-CALNAME:LeagueSphere – Jemand" in unfold(response.content.decode())

    def test_a_game_with_the_same_team_on_both_sides_is_skipped(self):
        weird = make_game(self.gameday, self.team, self.team)

        url = reverse(LIVETICKER_CALENDAR_TEAM, kwargs={"team_id": self.team.pk})
        with self.assertNumQueries(6):
            body = self.client.get(url).content.decode()

        assert f"game-{weird.pk}@" not in body
        assert body.count("BEGIN:VEVENT") == 1

    def test_assigned_placeholder_team_rows_are_kept(self):
        # Documented in calendar.calendar_games: the model has no placeholder
        # marker, an assigned row is shown like the ticker shows it; only a
        # NULL slot is skipped.
        placeholder = TeamFactory(name="Gewinner HF1", description="Gewinner HF1")
        game = make_game(self.gameday, placeholder, self.other_team)

        url = reverse(LIVETICKER_CALENDAR_TEAM, kwargs={"team_id": placeholder.pk})
        with self.assertNumQueries(6):
            body = self.client.get(url).content.decode()

        assert f"game-{game.pk}@" in body
        assert "SUMMARY:Gewinner HF1 – VAN" in unfold(body)

    def test_a_cancelled_gameday_marks_its_events_cancelled(self):
        GamedayNotice.objects.create(
            gameday=self.gameday,
            kind=GamedayNotice.KIND_CANCEL,
            message="Abgesagt wegen Sturm",
        )

        url = reverse(LIVETICKER_CALENDAR_TEAM, kwargs={"team_id": self.team.pk})
        with self.assertNumQueries(6):
            body = self.client.get(url).content.decode()

        assert "STATUS:CANCELLED" in unfold(body)

    def test_an_info_notice_does_not_cancel(self):
        GamedayNotice.objects.create(
            gameday=self.gameday, kind=GamedayNotice.KIND_INFO, message="Feld 2"
        )

        url = reverse(LIVETICKER_CALENDAR_TEAM, kwargs={"team_id": self.team.pk})
        with self.assertNumQueries(6):
            body = self.client.get(url).content.decode()

        assert "STATUS:CANCELLED" not in body

    def test_an_empty_info_notice_does_not_cancel(self):
        GamedayNotice.objects.create(
            gameday=self.gameday, kind=GamedayNotice.KIND_INFO, message=""
        )

        url = reverse(LIVETICKER_CALENDAR_TEAM, kwargs={"team_id": self.team.pk})
        with self.assertNumQueries(6):
            body = self.client.get(url).content.decode()

        assert "STATUS:CANCELLED" not in body

    def test_a_notice_change_busts_the_etag(self):
        url = reverse(LIVETICKER_CALENDAR_TEAM, kwargs={"team_id": self.team.pk})
        with self.assertNumQueries(6):
            etag = self.client.get(url)["ETag"]

        notice = GamedayNotice.objects.create(
            gameday=self.gameday, kind=GamedayNotice.KIND_CANCEL, message="Abgesagt"
        )
        with self.assertNumQueries(6):
            changed = self.client.get(url, HTTP_IF_NONE_MATCH=etag)
        assert changed.status_code == 200

        notice.message = "Abgesagt wegen Sturm"
        notice.save()
        with self.assertNumQueries(6):
            changed_again = self.client.get(url, HTTP_IF_NONE_MATCH=changed["ETag"])
        assert changed_again.status_code == 200

        notice.delete()
        with self.assertNumQueries(6):
            cleared = self.client.get(url, HTTP_IF_NONE_MATCH=changed_again["ETag"])
        assert cleared.status_code == 200

    def test_gameday_feed_is_available_for_the_game_context(self):
        url = reverse(
            LIVETICKER_CALENDAR_GAMEDAY, kwargs={"gameday_id": self.gameday.pk}
        )
        with self.assertNumQueries(6):
            response = self.client.get(url)

        assert response.status_code == 200
        assert f"game-{self.game.pk}@" in response.content.decode()

    def test_a_draft_gameday_feed_is_404(self):
        draft = GamedayFactory(status=Gameday.STATUS_DRAFT)
        url = reverse(LIVETICKER_CALENDAR_GAMEDAY, kwargs={"gameday_id": draft.pk})

        # The lookup plus the site menu rendered by the 404 page.
        with self.assertNumQueries(2):
            response = self.client.get(url)

        assert response.status_code == 404

    def test_description_links_to_the_gameday_and_the_liveticker(self):
        url = reverse(LIVETICKER_CALENDAR_TEAM, kwargs={"team_id": self.team.pk})
        with self.assertNumQueries(6):
            body = self.client.get(url).content.decode()

        expected_gameday = UrlService.build_absolute_url(
            LEAGUE_GAMEDAY_DETAIL, {"pk": self.gameday.pk}
        )
        expected_ticker = UrlService.build_absolute_url(
            LIVETICKER_V2_GAME,
            {"gameday_id": self.gameday.pk, "game_id": self.game.pk},
        )
        description = next(
            line for line in unfold(body) if line.startswith("DESCRIPTION:")
        )
        assert f"Spieltag: {expected_gameday}" in description
        assert f"Liveticker: {expected_ticker}" in description
        assert "\\n" in description


class TestCalendarScope(SimpleTestCase):
    def test_calendar_urls_are_outside_the_service_worker_scope(self):
        for name, key in (
            (LIVETICKER_CALENDAR_TEAM, "team_id"),
            (LIVETICKER_CALENDAR_LEAGUE, "league_id"),
            (LIVETICKER_CALENDAR_GAMEDAY, "gameday_id"),
        ):
            url = reverse(name, kwargs={key: 1})

            assert url.startswith("/liveticker/calendar/")
            assert not url.startswith(LIVETICKER_V2_SCOPE)
