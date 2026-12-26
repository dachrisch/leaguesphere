"""Club page gameday section: look ahead (max 3) and one team's last gameday."""

from datetime import timedelta
from types import SimpleNamespace

from django.test import TestCase
from django.utils import timezone

from gamedays.models import Gameday, Gameinfo
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    GamedayFactory,
    GameresultFactory,
    GameinfoFactory,
    LeagueFactory,
    SeasonFactory,
    TeamFactory,
)
from teammanager.team_dashboard_data import build_club_gameday_context


class ClubGamedayContextTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.club = ClubFactory(name="Munich Spatzen")
        cls.league = LeagueFactory(name="Kreisliga")
        cls.season = SeasonFactory(name="2026", slug="2026")
        cls.team_a = TeamFactory(
            name="Spatzen A", description="Munich Spatzen A", club=cls.club
        )
        cls.team_b = TeamFactory(
            name="Spatzen B", description="Munich Spatzen B", club=cls.club
        )
        cls.other = TeamFactory(
            name="Other", description="Other Team", club=ClubFactory(name="Other Club")
        )

    def _game(
        self,
        gameday,
        team,
        opponent,
        *,
        home=True,
        status=Gameinfo.STATUS_COMPLETED,
        **scores,
    ):
        game = GameinfoFactory(
            gameday=gameday,
            officials=self.team_a,
            status=status,
            scheduled=scores.pop("scheduled", "10:00"),
            field=1,
        )
        GameresultFactory(
            gameinfo=game,
            team=team,
            isHome=home,
            fh=scores.get("own_fh", 7 if home else 0),
            sh=scores.get("own_sh", 0),
            pa=scores.get("pa", 0),
        )
        GameresultFactory(
            gameinfo=game,
            team=opponent,
            isHome=not home,
            fh=scores.get("opp_fh", 0 if home else 7),
            sh=scores.get("opp_sh", 0),
        )
        return game

    def test_empty_context_without_a_season_or_teams(self):
        with self.assertNumQueries(0):
            assert build_club_gameday_context([], self.season, club=self.club) == {
                "upcoming": [],
                "last": None,
                "past_count": 0,
                "gameday_count": 0,
                "games_played": 0,
                "all_url": f"/club/{self.club.slug}/games/",
            }
            assert build_club_gameday_context([self.team_a], None)["last"] is None

    def test_upcoming_is_limited_to_the_three_nearest_games(self):
        today = timezone.localdate()
        for offset in (5, 1, 4, 2, 3):
            gameday = GamedayFactory(
                season=self.season,
                league=self.league,
                name=f"Spieltag +{offset}",
                date=today + timedelta(days=offset),
            )
            self._game(gameday, self.team_a, self.other)
        draft_gameday = GamedayFactory(
            season=self.season,
            league=self.league,
            name="Entwurf",
            date=today + timedelta(days=1),
            status=Gameday.STATUS_DRAFT,
        )
        self._game(draft_gameday, self.team_a, self.other)

        with self.assertNumQueries(2):
            context = build_club_gameday_context(
                [self.team_a], self.season, club=self.club, today=today
            )

        assert [game["gameday_name"] for game in context["upcoming"]] == [
            "Spieltag +1",
            "Spieltag +2",
            "Spieltag +3",
        ]
        assert context["upcoming"][0]["team_name"] == "Munich Spatzen A"
        assert context["upcoming"][0]["opponent"] == "Other Team"
        assert context["upcoming"][0]["team_id"] == self.team_a.pk
        assert context["gameday_count"] == 5
        assert context["last"] is None

    def test_last_gameday_shows_only_one_team_latest_gameday_in_query(self):
        today = timezone.localdate()
        old_gameday = GamedayFactory(
            season=self.season,
            league=self.league,
            name="Alt",
            date=today - timedelta(days=10),
        )
        self._game(old_gameday, self.team_a, self.other)
        latest_gameday = GamedayFactory(
            season=self.season,
            league=self.league,
            name="Neueste",
            date=today - timedelta(days=2),
        )
        self._game(latest_gameday, self.team_b, self.other)
        self._game(
            latest_gameday,
            self.team_b,
            self.other,
            status=Gameinfo.STATUS_COMPLETED,
            scheduled="12:00",
            own_fh=0,
            own_sh=0,
            opp_fh=3,
            opp_sh=0,
        )

        with self.assertNumQueries(2):
            context = build_club_gameday_context(
                [self.team_a, self.team_b], self.season, today=today
            )

        last = context["last"]
        assert last["gameday_name"] == "Neueste"
        assert last["team_id"] == self.team_b.pk
        assert last["team_name"] == "Munich Spatzen B"
        assert len(last["games"]) == 2
        assert all(game["team_id"] == self.team_b.pk for game in last["games"])
        assert [game["outcome"] for game in last["games"]] == ["win", "loss"]
        assert context["games_played"] == 3
        assert context["past_count"] == 2
        assert context["all_url"] == ""

    def test_a_game_without_an_opponent_row_uses_a_dash(self):
        today = timezone.localdate()
        gameday = GamedayFactory(
            season=self.season,
            league=self.league,
            name="Einzelspiel",
            date=today - timedelta(days=1),
        )
        game = GameinfoFactory(
            gameday=gameday,
            officials=self.team_a,
            status=Gameinfo.STATUS_COMPLETED,
        )
        GameresultFactory(gameinfo=game, team=self.team_a, isHome=True, fh=1, sh=0)

        with self.assertNumQueries(2):
            context = build_club_gameday_context(
                [self.team_a], self.season, today=today
            )

        assert context["last"]["opponent"] == "—"
        assert context["last"]["opponent_url"] == ""

    def test_teams_without_pk_are_ignored(self):
        with self.assertNumQueries(0):
            context = build_club_gameday_context(
                [SimpleNamespace(pk=None)], self.season
            )
        assert context["upcoming"] == []
