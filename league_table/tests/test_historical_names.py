"""Historical team names in league tables and former-name search (#3266)."""

from datetime import date

from django.test import TestCase
from django.urls import reverse
from django.utils.translation import override

from gamedays.models import (
    Gameday,
    Gameinfo,
    Gameresult,
    SeasonLeagueTeam,
    Team,
    TeamNameHistory,
)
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


def _game(gameday, home, away, home_points, away_points):
    game = GameinfoFactory(
        gameday=gameday,
        officials=home,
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


class HistoricalLeagueTableTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.league = LeagueFactory(name="Liga Historisch")
        cls.season_2026 = SeasonFactory(name="2026")
        cls.season_2027 = SeasonFactory(name="2027")
        cls.team = TeamFactory(name="Team BA", description="Team BA")
        cls.rival = TeamFactory(name="Rival", description="Rival")
        TeamNameHistory.objects.create(
            team=cls.team,
            description="Team A",
            name="Team A",
            display_name="",
            valid_from=None,
            valid_until=date(2027, 1, 1),
        )
        cls.config_2026 = LeagueSeasonConfigFactory(
            league=cls.league, season=cls.season_2026
        )
        cls.config_2027 = LeagueSeasonConfigFactory(
            league=cls.league,
            season=cls.season_2027,
            ruleset=cls.config_2026.ruleset,
        )
        for config in (cls.config_2026, cls.config_2027):
            config.leagues_for_league_points.add(cls.league)
            for order, key in enumerate(["win_quotient", "overall_point_diff"]):
                LeagueRulesetTieBreak.objects.get_or_create(
                    ruleset=config.ruleset,
                    step=TieBreakStepFactory(key=key),
                    order=order,
                )
        for season in (cls.season_2026, cls.season_2027):
            membership = SeasonLeagueTeam.objects.create(
                season=season, league=cls.league
            )
            membership.teams.add(cls.team, cls.rival)

        gameday_2026 = GamedayFactory(
            league=cls.league,
            season=cls.season_2026,
            date=date(2026, 5, 1),
            status=Gameday.STATUS_PUBLISHED,
        )
        # Team A finishes 2nd in 2026.
        _game(gameday_2026, cls.rival, cls.team, 21, 14)
        gameday_2027 = GamedayFactory(
            league=cls.league,
            season=cls.season_2027,
            date=date(2027, 5, 1),
            status=Gameday.STATUS_PUBLISHED,
        )
        _game(gameday_2027, cls.team, cls.rival, 28, 0)

    # query-assertion-exempt: payload contract; query flatness pinned below
    def test_2026_table_shows_name_of_its_time_and_no_former_hint(self):
        table = LeagueTableService(self.config_2026).get_standing()
        row = table[table["team_id"] == self.team.pk].iloc[0]
        assert row["team__description"] == "Team A"
        assert row["team__formerly"] == ""
        assert row["team__search_text"] == "Team A"
        assert row["rank"] == 2

    # query-assertion-exempt: payload contract; query flatness pinned below
    def test_2027_current_table_shows_current_name_and_formerly_hint(self):
        table = LeagueTableService(self.config_2027).get_standing()
        row = table[table["team_id"] == self.team.pk].iloc[0]
        assert row["team__description"] == "Team BA"
        assert row["team__formerly"] == "Team A"
        assert "Team A" in row["team__search_text"]
        assert "Team BA" in row["team__search_text"]

    # query-assertion-exempt: payload contract
    def test_public_standings_rows_keep_existing_fields_and_add_formerly(self):
        rows = standing_rows(LeagueTableService(self.config_2026))
        row = next(row for row in rows if row["team_id"] == self.team.pk)
        assert row["team__description"] == "Team A"
        assert row["team__formerly"] == ""

    # query-assertion-exempt: helper truth table over empty tables
    def test_historical_names_helper_returns_empty_tables_unchanged(self):
        import pandas as pd

        service = LeagueTableService(self.config_2027)
        empty = pd.DataFrame()
        assert service._with_historical_names(empty, self.season_2027).empty
        no_team = pd.DataFrame({"team__description": ["X"]})
        result = service._with_historical_names(no_team, self.season_2027)
        assert "team_id" not in result.columns

    # query-assertion-exempt: template rendering contract
    def test_league_table_page_renders_historical_and_current_names(self):
        with override("de"):
            historical = self.client.get(
                reverse(
                    "league-table-overall-table-by-slug-and-table",
                    kwargs={
                        "league": self.league.slug,
                        "season": self.season_2026.slug,
                    },
                )
            )
            current = self.client.get(
                reverse(
                    "league-table-overall-table-by-slug-and-table",
                    kwargs={
                        "league": self.league.slug,
                        "season": self.season_2027.slug,
                    },
                )
            )
        historical_html = historical.content.decode()
        current_html = current.content.decode()
        assert "Team A" in historical_html
        assert "Team BA" not in historical_html
        assert "Team BA" in current_html
        assert "ehemals" in current_html
        assert "Team A" in current_html
        assert "Team A" in current_html  # search text includes the former name

    # query-assertion-exempt: flat query count is asserted against a growing team list
    def test_table_query_count_does_not_grow_with_more_teams(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        def count_queries():
            with CaptureQueriesContext(connection) as ctx:
                LeagueTableService(self.config_2027).get_standing()
            return len(ctx)

        small = count_queries()
        for index in range(3):
            extra = TeamFactory(name=f"Extra {index}", description=f"Extra {index}")
            TeamNameHistory.objects.create(
                team=extra,
                description=f"Former Extra {index}",
                valid_until=date(2027, 1, 1),
            )
            membership = SeasonLeagueTeam.objects.get(
                season=self.season_2027, league=self.league
            )
            membership.teams.add(extra)
        assert count_queries() == small
