"""The demo leagues are ready for a matchday (issue #3423, bug 7)."""

from django.core.management import call_command
from django.test import TestCase

from gamedays.models import League, Season
from gamedays.service.league_readiness import missing_setup
from league_manager.management.commands.seed_demo_data import Command
from league_table.models import LeagueSeasonConfig
from league_table.service.league_table_service import LeagueTableService
from league_table.tests.test_default_ruleset import shared_default
from passcheck.models import EligibilityRule


class TestSeedLeagueSetup(TestCase):
    def test_the_four_leagues_can_check_passes_and_show_a_table(self):
        shared_default("win_quotient")
        call_command("seed_demo_data", verbosity=0)
        leagues = Command().create_leagues()
        season = Season.objects.get(name="2025/2026")
        with self.assertNumQueries(2):
            self.assertEqual(missing_setup(None, leagues, season), {})
        for config in LeagueSeasonConfig.objects.filter(league__in=leagues):
            self.assertFalse(LeagueTableService(config).get_standing().empty)

    def test_a_second_run_changes_nothing(self):
        league = League.objects.create(name="Premier Division")
        season = Season.objects.create(name="2025/2026")
        command = Command()
        command.create_league_setup([season], [league])
        EligibilityRule.objects.update(max_gamedays=3)
        with self.assertNumQueries(4):  # the rule, its league, the config + ruleset
            command.create_league_setup([season], [league])
        self.assertEqual(EligibilityRule.objects.get().max_gamedays, 3)
        self.assertEqual(LeagueSeasonConfig.objects.count(), 1)
