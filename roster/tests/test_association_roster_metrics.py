"""Association roster aggregate branches (#3564)."""

from django.test import TestCase

from gamedays.models import Association, Club, Season, Team
from roster.models import SidelineRole
from roster.service.association_roster_metrics import association_category_counts
from roster.tests.setup_factories.factories_roster import (
    PlayerFactory,
    PlayerlistFactory,
)


class AssociationRosterMetricsTest(TestCase):
    def setUp(self):
        self.association = Association.objects.create(abbr="AFVD", name="AFVD")
        self.club = Club.objects.create(name="Club", association=self.association)
        self.season = Season.objects.create(name="2030")
        self.team = Team.objects.create(
            name="Team",
            description="Team",
            location="x",
            club=self.club,
            association=self.association,
            category="u19",
        )
        self.empty = Association.objects.create(abbr="EMPTY", name="Empty")

    def test_empty_association_has_no_rows_branch(self):
        with self.assertNumQueries(1):
            assert association_category_counts(self.empty, None) == {}

    def test_season_none_counts_teams_only(self):
        with self.assertNumQueries(1):
            counts = association_category_counts(self.association, None)
        assert counts == {"youth": {"teams": 1, "players": 0, "sideline": 0}}

    def test_season_without_playerlists_skips_the_rows_loop(self):
        with self.assertNumQueries(2):
            counts = association_category_counts(self.association, self.season)
        assert counts == {"youth": {"teams": 1, "players": 0, "sideline": 0}}

    def test_season_rows_count_players_and_sideline(self):
        role, _ = SidelineRole.objects.get_or_create(
            name="Trainer", defaults={"sort_order": 0}
        )
        PlayerlistFactory(team=self.team, player=PlayerFactory(), season=self.season)
        PlayerlistFactory(
            team=self.team,
            player=PlayerFactory(),
            jersey_number=None,
            sideline_role=role,
            season=self.season,
        )
        with self.assertNumQueries(2):
            counts = association_category_counts(self.association, self.season)
        assert counts == {"youth": {"teams": 1, "players": 1, "sideline": 1}}
