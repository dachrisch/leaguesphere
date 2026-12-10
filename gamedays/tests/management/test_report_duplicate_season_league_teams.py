from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from gamedays.tests.setup_factories.factories import (
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
)


class ReportDuplicateSeasonLeagueTeamsTest(TestCase):
    def _call(self):
        out = StringIO()
        call_command("report_duplicate_season_league_teams", stdout=out)
        return out.getvalue()

    def test_reports_nothing_when_there_are_no_duplicates(self):
        season = SeasonFactory(name="2026/2027")
        SeasonLeagueTeamFactory(
            season=season, league=LeagueFactory(name="Premier Division")
        )

        with self.assertNumQueries(1):
            output = self._call()

        assert "Keine Duplikate" in output

    # Reporting existing duplicates is covered by
    # gamedays/tests/migrations/test_unique_season_league_team.py: since R2-1
    # the database refuses a duplicate, so that test drops the constraint to
    # seed historic rows.
