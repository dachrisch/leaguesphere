"""Club filter and ETag for the game-progress feed (#3244)."""

from datetime import time, timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from gamedays.models import (
    Club,
    Gameinfo,
    Gameday,
    Gameresult,
    League,
    Season,
    Team,
    TeamCategory,
)
from gamedays.service.sg_service import set_sg_clubs
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    SeasonFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches

URL = "/api/game-progress/"
# Filled in once the view's fixed query budget is pinned (ETag state + feed).
EXPECTED_QUERIES = 14


def _team(name, description, *, club=None, category="", is_sg=False):
    return Team.objects.create(
        name=name,
        description=description,
        location="Augsburg",
        club=club,
        category=category,
        is_sg=is_sg,
    )


class GameProgressClubFilterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.now().date()
        cls.author = User.objects.create_user(username="progress-club-author")
        cls.season = SeasonFactory(name="2026", slug="2026-club")
        cls.league = League.objects.create(name="Club League", slug="club-league")
        cls.club = Club.objects.create(
            name="Club One",
            slug="club-one",
            venue_name="Venue One",
            venue_street="Street One 1",
        )
        cls.other_club = Club.objects.create(
            name="Club Two", slug="club-two", venue_name="Venue Two"
        )
        cls.team = _team(
            "Club One Herren",
            "Club One Herren",
            club=cls.club,
            category=TeamCategory.ADULTS,
        )
        cls.sg = _team("SG One", "SG One", category=TeamCategory.WOMEN, is_sg=True)
        set_sg_clubs(cls.sg, [cls.club, cls.other_club], actor=None)
        cls.other_team = _team(
            "Club Two Herren",
            "Club Two Herren",
            club=cls.other_club,
            category=TeamCategory.ADULTS,
        )
        cls.team_game_day = GamedayFactory(
            season=cls.season,
            league=cls.league,
            date=cls.today,
            name="Team Game Day",
            address="Somewhere",
            status=Gameday.STATUS_PUBLISHED,
        )
        cls._game(cls.team_game_day, cls.team, cls.other_team)
        cls.sg_day = GamedayFactory(
            season=cls.season,
            league=cls.league,
            date=cls.today + timedelta(days=1),
            name="SG Day",
            address="Somewhere",
            status=Gameday.STATUS_PUBLISHED,
        )
        cls._game(cls.sg_day, cls.sg, cls.other_team)
        cls.venue_day = GamedayFactory(
            season=cls.season,
            league=cls.league,
            date=cls.today + timedelta(days=2),
            name="Venue Day",
            address="Venue One, Gate 3",
            status=Gameday.STATUS_PUBLISHED,
        )
        cls.other_day = GamedayFactory(
            season=cls.season,
            league=cls.league,
            date=cls.today + timedelta(days=3),
            name="Other Day",
            address="Venue Two",
            status=Gameday.STATUS_PUBLISHED,
        )
        cls.draft_day = GamedayFactory(
            season=cls.season,
            league=cls.league,
            date=cls.today,
            name="Draft Day",
            address="Venue One",
            status=Gameday.STATUS_DRAFT,
        )
        cls._game(cls.draft_day, cls.team, cls.other_team)

    @staticmethod
    def _game(gameday, home, away):
        game = Gameinfo.objects.create(
            gameday=gameday,
            scheduled=time(10, 0),
            field=1,
            officials=home,
            status=Gameinfo.STATUS_COMPLETED,
        )
        game.gameresult_set.create(team=home, isHome=True, fh=7, sh=0, pa=0)
        game.gameresult_set.create(team=away, isHome=False)
        return game

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.author)
        pin_request_path_caches()

    def names(self, params=None):
        response = self.client.get(URL, params or {})
        assert response.status_code == 200, response.content
        return [row["name"] for row in response.json()["results"]]

    def test_club_filter_matches_team_games_sg_membership_and_venue(self):
        with self.assertNumQueries(14):
            names = self.names({"club": self.club.slug})
        assert names == ["Team Game Day", "SG Day", "Venue Day"]

    def test_club_filter_by_id_and_other_club_do_not_leak_non_member_sg(self):
        with self.assertNumQueries(14):
            other_names = self.names({"club": self.other_club.pk})
        assert other_names == ["Team Game Day", "SG Day", "Other Day"]
        outsider = Club.objects.create(name="Outsider", slug="outsider")
        with self.assertNumQueries(11):
            assert self.names({"club": outsider.slug}) == []

    def test_unknown_or_malformed_club_returns_empty_200(self):
        for raw in ("no-such-club", "999999", "²"):
            with self.assertNumQueries(10):
                assert self.names({"club": raw}) == []
        with self.assertNumQueries(9):
            assert self.names({"club": "   "}) == []

    def test_club_filter_combines_with_league_and_season(self):
        with self.assertNumQueries(14):
            combined = self.names(
                {"club": self.club.slug, "league": "Club", "season": "2026"}
            )
        assert combined == ["Team Game Day", "SG Day", "Venue Day"]
        with self.assertNumQueries(11):
            assert self.names({"club": self.club.slug, "league": "No Match"}) == []

    def test_draft_gamedays_stay_hidden_for_club_filter(self):
        with self.assertNumQueries(14):
            names = self.names({"club": self.club.slug})
        assert "Draft Day" not in names

    def test_query_count_is_flat_with_more_gamedays_and_teams(self):
        self.client.get(URL, {"club": self.club.slug})
        with self.assertNumQueries(EXPECTED_QUERIES):
            self.client.get(URL, {"club": self.club.slug})

        extra_team = _team(
            "Club One Extra",
            "Club One Extra",
            club=self.club,
            category=TeamCategory.YOUTH_U13,
        )
        for index in range(4):
            day = GamedayFactory(
                season=self.season,
                league=self.league,
                date=self.today + timedelta(days=4 + index),
                name=f"Extra Day {index}",
                address="Elsewhere",
                status=Gameday.STATUS_PUBLISHED,
            )
            self._game(day, extra_team, self.other_team)
        pin_request_path_caches()
        with self.assertNumQueries(EXPECTED_QUERIES):
            self.client.get(URL, {"club": self.club.slug})

    def test_etag_returns_304_and_changes_on_score_status_and_filter(self):
        with self.assertNumQueries(14):
            first = self.client.get(URL, {"club": self.club.slug})
        assert first.status_code == 200
        etag = first["ETag"]
        assert (
            self.client.get(
                URL, {"club": self.club.slug}, HTTP_IF_NONE_MATCH=etag
            ).status_code
            == 304
        )

        result = Gameresult.objects.filter(
            gameinfo__gameday=self.team_game_day, isHome=True
        ).first()
        result.fh = 14
        result.save()
        after_score = self.client.get(
            URL, {"club": self.club.slug}, HTTP_IF_NONE_MATCH=etag
        )
        assert after_score.status_code == 200
        assert after_score["ETag"] != etag

        etag = after_score["ETag"]
        game = Gameinfo.objects.get(gameday=self.team_game_day)
        game.status = "Gestartet"
        game.save()
        after_status = self.client.get(
            URL, {"club": self.club.slug}, HTTP_IF_NONE_MATCH=etag
        )
        assert after_status.status_code == 200
        assert after_status["ETag"] != etag

        etag = after_status["ETag"]
        assert (
            self.client.get(
                URL, {"club": self.other_club.slug}, HTTP_IF_NONE_MATCH=etag
            ).status_code
            == 200
        )

    def test_etag_changes_on_team_and_club_edits(self):
        with self.assertNumQueries(14):
            etag = self.client.get(URL, {"club": self.club.slug})["ETag"]
        self.team.description = "Club One Herren Neu"
        self.team.save()
        after_team = self.client.get(
            URL, {"club": self.club.slug}, HTTP_IF_NONE_MATCH=etag
        )
        assert after_team.status_code == 200
        assert after_team["ETag"] != etag

        etag = after_team["ETag"]
        self.club.venue_city = "Augsburg"
        self.club.save()
        after_club = self.client.get(
            URL, {"club": self.club.slug}, HTTP_IF_NONE_MATCH=etag
        )
        assert after_club.status_code == 200
        assert after_club["ETag"] != etag

    def test_etag_changes_when_window_rolls_over(self):
        with self.assertNumQueries(13):
            first = self.client.get(URL)
        etag = first["ETag"]
        later = timezone.now() + timedelta(days=15)
        with mock.patch("django.utils.timezone.now", return_value=later):
            again = self.client.get(URL, HTTP_IF_NONE_MATCH=etag)
        assert again.status_code == 200

    def test_etag_changes_on_league_and_season_rename(self):
        with self.assertNumQueries(13):
            etag = self.client.get(URL)["ETag"]
        self.league.name = "Club League Neu"
        self.league.save()
        after_league = self.client.get(URL, HTTP_IF_NONE_MATCH=etag)
        assert after_league.status_code == 200
        assert after_league["ETag"] != etag

        etag = after_league["ETag"]
        self.season.name = "2027"
        self.season.save()
        after_season = self.client.get(URL, HTTP_IF_NONE_MATCH=etag)
        assert after_season.status_code == 200
        assert after_season["ETag"] != etag

    def test_etag_changes_when_sg_membership_changes_club_filter(self):
        with self.assertNumQueries(14):
            etag = self.client.get(URL, {"club": self.club.slug})["ETag"]
        outsider = Club.objects.create(name="Outsider", slug="outsider")
        set_sg_clubs(self.sg, [self.other_club, outsider], actor=None)
        after = self.client.get(URL, {"club": self.club.slug}, HTTP_IF_NONE_MATCH=etag)
        assert after.status_code == 200
        assert after["ETag"] != etag
        assert after.json()["count"] == 2

    def test_anonymous_is_refused(self):
        anonymous = APIClient()
        with self.assertNumQueries(1):
            response = anonymous.get(URL, {"club": self.club.slug})
        assert response.status_code == 401
