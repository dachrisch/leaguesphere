"""A draft gameday never ranks in the standings (#3312 review).

``LeagueTableService.get_standing`` is the one source of the public league
table, the dashboard standings and the snapshot, so the draft rule is tested
here once and then through the dashboard.
"""

from datetime import date

from django.test import TestCase
from django.urls import reverse

from gamedays.models import Gameday, Gameinfo, SeasonLeagueTeam
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    LeagueFactory,
    SeasonFactory,
    TeamFactory,
)
from league_table.api.standings import standing_rows
from league_table.models import LeagueRulesetTieBreak
from league_table.service.league_table_service import LeagueTableService
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
    TieBreakStepFactory,
)


def _game(gameday, home, away, home_points=14, away_points=7):
    game = GameinfoFactory(
        gameday=gameday,
        status=Gameinfo.STATUS_COMPLETED,
        standing="Gruppe 1",
    )
    GameresultFactory(
        gameinfo=game,
        team=home,
        isHome=True,
        fh=home_points,
        sh=0,
        pa=away_points,
    )
    GameresultFactory(
        gameinfo=game,
        team=away,
        isHome=False,
        fh=away_points,
        sh=0,
        pa=home_points,
    )
    return game


class DraftGamedayStandingsTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.league = LeagueFactory(name="Liga Draft")
        cls.season = SeasonFactory(name="2026")
        cls.home = TeamFactory(name="Home", description="Home Team")
        cls.away = TeamFactory(name="Away", description="Away Team")
        # Only ever named by the draft game: no SeasonLeagueTeam membership.
        cls.draft_only = TeamFactory(name="Draft", description="Draft Only")
        cls.config = LeagueSeasonConfigFactory(league=cls.league, season=cls.season)
        cls.config.leagues_for_league_points.add(cls.league)
        for order, key in enumerate(("win_quotient", "overall_point_diff"), start=1):
            LeagueRulesetTieBreak.objects.get_or_create(
                ruleset=cls.config.ruleset,
                step=TieBreakStepFactory(key=key),
                order=order,
            )
        membership = SeasonLeagueTeam.objects.create(
            season=cls.season, league=cls.league
        )
        membership.teams.add(cls.home, cls.away)

    def _gameday(self, status):
        return GamedayFactory(
            league=self.league,
            season=self.season,
            date=date(2026, 5, 1),
            status=status,
        )

    def _rows(self):
        return standing_rows(LeagueTableService(self.config))

    def test_a_finished_game_on_a_draft_gameday_does_not_rank(self):
        _game(self._gameday(Gameday.STATUS_DRAFT), self.home, self.draft_only)

        with self.assertNumQueries(10):
            rows = self._rows()

        assert self.draft_only.pk not in {row["team_id"] for row in rows}
        assert all(row["games_played"] == 0 for row in rows)

    def test_a_finished_game_on_a_published_gameday_ranks(self):
        _game(self._gameday(Gameday.STATUS_PUBLISHED), self.home, self.away)

        with self.assertNumQueries(10):
            rows = self._rows()

        home = next(row for row in rows if row["team_id"] == self.home.pk)
        assert home["games_played"] == 1
        assert home["win_points"] > 0

    # query-assertion-exempt: template rendering contract
    def test_public_league_table_page_hides_a_draft_gamedays_team(self):
        _game(self._gameday(Gameday.STATUS_DRAFT), self.home, self.draft_only)

        response = self.client.get(
            reverse(
                "league-table-overall-table-by-slug-and-table",
                kwargs={"league": self.league.slug, "season": self.season.slug},
            )
        )

        assert response.status_code == 200
        assert "Draft Only" not in response.content.decode()
