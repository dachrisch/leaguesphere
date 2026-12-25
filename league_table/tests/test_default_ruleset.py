"""A league season without a ruleset is ranked by the shared default one."""

from django.test import TestCase

from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from league_table.api.standings import build_standings
from league_table.api.tests.test_league_table_api import LeagueTableApiTestBase
from league_table.models import LeagueRuleset, LeagueRulesetTieBreak
from league_table.service.league_table_service import LeagueTableService
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueRulesetFactory,
    LeagueSeasonConfigFactory,
    TieBreakStepFactory,
)


def shared_default(*keys):
    """The ruleset migration 0011 seeds, with these steps (CI runs without it)."""
    ruleset, _ = LeagueRuleset.objects.get_or_create(
        name=LeagueRuleset.SHARED_DEFAULT_NAME
    )
    LeagueRulesetTieBreak.objects.filter(ruleset=ruleset).delete()
    for order, key in enumerate(keys):
        LeagueRulesetTieBreak.objects.create(
            ruleset=ruleset, step=TieBreakStepFactory(key=key), order=order
        )
    return ruleset


class SharedDefaultTest(TestCase):
    def test_it_is_the_shared_ruleset_and_needs_ranking_steps(self):
        ruleset = shared_default("win_quotient", "overall_point_diff")
        with self.assertNumQueries(1):
            assert LeagueRuleset.shared_default() == ruleset
        shared_default()
        with self.assertNumQueries(1):
            assert LeagueRuleset.shared_default() is None

    def test_a_leagues_own_ruleset_is_never_the_default(self):
        ruleset = shared_default("win_quotient")
        ruleset.league = LeagueSeasonConfigFactory().league
        ruleset.save()
        with self.assertNumQueries(1):
            assert LeagueRuleset.shared_default() is None

    def test_a_configured_ruleset_wins(self):
        shared_default("win_quotient")
        config = LeagueSeasonConfigFactory(ruleset=LeagueRulesetFactory(name="Own"))
        with self.assertNumQueries(0):
            assert config.effective_ruleset().name == "Own"


class TableWithoutRulesetTest(LeagueTableApiTestBase):
    def setUp(self):
        super().setUp()
        self.config.ruleset = None
        self.config.save()
        self.url = f"/leaguetable/{self.league.slug}/{self.season.slug}/"

    def test_the_page_ranks_by_the_default(self):
        shared_default("win_quotient")
        pin_request_path_caches()
        with self.assertNumQueries(14):
            response = self.client.get(self.url)
        assert response.status_code == 200
        content = response.content.decode()
        assert content.index("Titans") < content.index("Sharks")

    def test_the_api_names_the_ranking_it_used(self):
        shared_default("win_quotient", "overall_point_diff")
        with self.assertNumQueries(13):
            [table] = build_standings([self.config])
        assert table["ranking"] == ["win_quotient", "overall_point_diff"]
        assert [row["team__description"] for row in table["rows"]] == [
            "Titans",
            "Sharks",
        ]

    def test_without_a_usable_default_the_table_is_empty(self):
        shared_default()
        with self.assertNumQueries(1):
            assert LeagueTableService(self.config).get_standing().empty
