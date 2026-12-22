"""Historical team names in match reports (#3266)."""

from datetime import date

from django.test import TestCase

from gamedays.models import (
    Gameinfo,
    Gameresult,
    TeamNameHistory,
)
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    TeamFactory,
)
from matchreport.service.report_data import _team_name, load_gameday_report


class HistoricalMatchReportTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.home = TeamFactory(name="Team BA", description="Team BA")
        cls.away = TeamFactory(name="Away", description="Away")
        TeamNameHistory.objects.create(
            team=cls.home,
            description="Team A",
            name="Team A",
            valid_until=date(2027, 1, 1),
        )
        cls.gameday = GamedayFactory(
            date=date(2026, 5, 1),
            status="PUBLISHED",
        )
        cls.game = GameinfoFactory(
            gameday=cls.gameday,
            officials=cls.home,
            status=Gameinfo.STATUS_COMPLETED,
        )
        GameresultFactory(
            gameinfo=cls.game, team=cls.home, isHome=True, fh=20, sh=0, pa=0
        )
        GameresultFactory(
            gameinfo=cls.game, team=cls.away, isHome=False, fh=0, sh=0, pa=20
        )

    # query-assertion-exempt: historical name contract
    def test_report_uses_names_valid_on_the_gameday_date(self):
        with self.assertNumQueries(9):
            report = load_gameday_report(self.gameday, rosters=False)
        game = report.games[0]
        assert game.home.name == "Team A"
        assert game.away.name == "Away"
        assert game.officiating_team == "Team A"

    # query-assertion-exempt: historical name contract
    def test_report_uses_current_name_after_the_rename_date(self):
        later = GamedayFactory(date=date(2027, 5, 1), status="PUBLISHED")
        gameinfo = GameinfoFactory(
            gameday=later, officials=self.home, status=Gameinfo.STATUS_COMPLETED
        )
        GameresultFactory(
            gameinfo=gameinfo, team=self.home, isHome=True, fh=7, sh=0, pa=0
        )
        GameresultFactory(
            gameinfo=gameinfo, team=self.away, isHome=False, fh=0, sh=0, pa=7
        )
        report = load_gameday_report(later, rosters=False)
        assert report.games[0].home.name == "Team BA"
        assert report.games[0].officiating_team == "Team BA"

    # query-assertion-exempt: helper fallback contract
    def test_team_name_without_history_uses_current_description(self):
        assert _team_name(self.home) == "Team BA"
        assert _team_name(None) == ""

    # query-assertion-exempt: flat query count is asserted against a growing scope
    def test_report_query_count_is_flat_with_more_history_rows(self):
        small = None
        for index in range(3):
            extra = TeamFactory(name=f"Extra {index}", description=f"Extra {index}")
            TeamNameHistory.objects.create(
                team=extra,
                description=f"Former Extra {index}",
                valid_until=date(2027, 1, 1),
            )
            gameinfo = GameinfoFactory(
                gameday=self.gameday,
                officials=extra,
                status=Gameinfo.STATUS_COMPLETED,
            )
            GameresultFactory(
                gameinfo=gameinfo, team=extra, isHome=True, fh=1, sh=0, pa=0
            )
            GameresultFactory(
                gameinfo=gameinfo, team=self.away, isHome=False, fh=0, sh=0, pa=1
            )
            from django.db import connection
            from django.test.utils import CaptureQueriesContext

            with CaptureQueriesContext(connection) as ctx:
                load_gameday_report(self.gameday, rosters=False)
            if small is None:
                small = len(ctx)
            else:
                assert len(ctx) == small
