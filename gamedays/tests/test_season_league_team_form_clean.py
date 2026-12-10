"""``SeasonLeagueTeamForm.clean`` without a season or league (R2-1 touched it)."""

from django.test import TestCase

from gamedays.forms import SeasonLeagueTeamForm


class SeasonLeagueTeamFormCleanTest(TestCase):
    def test_without_season_and_league_no_duplicate_check_runs(self):
        form = SeasonLeagueTeamForm(data={})

        with self.assertNumQueries(0):
            assert not form.is_valid()

        assert "season" in form.errors
        assert "league" in form.errors
        assert "__all__" not in form.errors
