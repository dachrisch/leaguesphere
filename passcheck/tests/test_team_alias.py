"""Former short-name aliases keep the passcheck team lookup working (#3266)."""

from datetime import date

from django.test import TestCase

from gamedays.models import TeamNameHistory
from gamedays.tests.setup_factories.factories import TeamFactory
from passcheck.service.passcheck_service import PasscheckService


class PasscheckTeamAliasTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.team = TeamFactory(name="Team BA", description="Team BA")
        TeamNameHistory.objects.create(
            team=cls.team,
            description="Team A",
            name="Team A",
            valid_until=date(2026, 1, 1),
        )

    # query-assertion-exempt: lookup contract
    def test_current_short_name_resolves_in_one_query(self):
        with self.assertNumQueries(1):
            assert PasscheckService()._get_team("Team BA") == self.team

    # query-assertion-exempt: lookup contract
    def test_former_short_name_resolves_to_the_same_team(self):
        with self.assertNumQueries(1):
            assert PasscheckService()._get_team("Team A") == self.team

    # query-assertion-exempt: lookup contract
    def test_unknown_short_name_is_none(self):
        assert PasscheckService()._get_team("Missing") is None
