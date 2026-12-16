"""§59 classification: same Verein + upward = no transfer (plan Phase 4)."""

from django.test import SimpleTestCase, TestCase

from gamedays.models import Person, SeasonLeagueTeam
from gamedays.tests.setup_factories.factories import (
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from passcheck.models import EligibilityRule, TeamRelationship
from roster.models import Playerlist
from roster.service.transfer_ban_service import TransferClassifier
from roster.tests.setup_factories.factories_roster import (
    PlayerlistFactory,
)


class TestTransferClassifier(TestCase):
    def setUp(self):
        self.season = SeasonFactory(name="2030")
        self.lower = LeagueFactory(name="Lower League")
        self.higher = LeagueFactory(name="Higher League")
        self.source = TeamFactory(name="Club Youth")
        self.target = TeamFactory(name="Club Adults")
        SeasonLeagueTeamFactory(
            season=self.season, league=self.lower, teams=[self.source]
        )
        SeasonLeagueTeamFactory(
            season=self.season, league=self.higher, teams=[self.target]
        )
        self.row = PlayerlistFactory(
            team=self.source,
            player__person__sex=Person.MALE,
            season=self.season,
        )

    def same_club(self):
        relationship = TeamRelationship.objects.create(
            team=self.source, league=self.lower
        )
        relationship.additional_teams.add(self.target)

    def upward(self):
        rule = EligibilityRule.objects.create(
            league=self.higher, max_gamedays=3, minimum_player_strength=0
        )
        rule.eligible_in.add(self.lower)

    def test_same_club_upward_is_no_transfer(self):
        self.same_club()
        self.upward()
        with self.assertNumQueries(6):
            is_transfer, reason = TransferClassifier.classify(self.row, self.target)
        assert is_transfer is False
        assert "§59" in reason

    def test_same_club_downward_is_a_transfer(self):
        self.same_club()
        with self.assertNumQueries(6):
            is_transfer, _ = TransferClassifier.classify(self.row, self.target)
        assert is_transfer is True

    def test_same_club_same_league_is_a_transfer(self):
        SeasonLeagueTeam.objects.get(season=self.season, league=self.higher).teams.add(
            self.source
        )
        relationship = TeamRelationship.objects.create(
            team=self.source, league=self.lower
        )
        relationship.additional_teams.add(self.target)
        rule = EligibilityRule.objects.create(
            league=self.higher, max_gamedays=3, minimum_player_strength=0
        )
        rule.eligible_in.add(self.higher)
        with self.assertNumQueries(6):
            is_transfer, _ = TransferClassifier.classify(self.row, self.target)
        assert is_transfer is True

    def test_other_club_upward_is_a_transfer(self):
        self.upward()
        with self.assertNumQueries(6):
            is_transfer, _ = TransferClassifier.classify(self.row, self.target)
        assert is_transfer is True

    def test_a_team_without_relationship_is_its_own_club(self):
        with self.assertNumQueries(6):
            is_transfer, reason = TransferClassifier.classify(self.row, self.target)
        assert is_transfer is True
        assert "Anderer Verein" in reason


class TestClubReader(TestCase):
    def test_a_relationship_without_partners_keeps_separate_groups(self):
        from core.roster_port import club_groups

        first = TeamFactory(name="Lonely One")
        second = TeamFactory(name="Lonely Two")
        TeamRelationship.objects.create(team=first, league=LeagueFactory())
        with self.assertNumQueries(1):
            groups = club_groups([first.pk, second.pk])
        assert groups[first.pk] == first.pk
        assert groups[second.pk] == second.pk

    def test_a_chain_group_resolves_to_the_smallest_id(self):
        from core.roster_port import club_groups

        first = TeamFactory(name="Chain First")
        second = TeamFactory(name="Chain Second")
        league = LeagueFactory()
        one = TeamRelationship.objects.create(team=second, league=league)
        one.additional_teams.add(first)
        with self.assertNumQueries(1):
            groups = club_groups([first.pk, second.pk])
        assert groups == {first.pk: first.pk, second.pk: first.pk}


class TestClubReaderUnionFind(SimpleTestCase):
    def test_the_union_find_compresses_a_chain(self):
        # The database's edge order is not guaranteed; this order is the one
        # that builds a chain (4 -> 3 -> 2 -> 1) and a repeated edge.
        from passcheck.service.club_reader import group_teams

        groups = group_teams([1, 2, 3, 4], [(3, 4), (2, 3), (2, 1), (2, 4)])
        assert groups == {1: 1, 2: 1, 3: 1, 4: 1}


class TestClubReaderWiring(SimpleTestCase):
    def test_the_club_reader_must_be_registered(self):
        from core import roster_port
        from passcheck.service.club_reader import PasscheckClubReader

        roster_port.unregister_club_reader()
        try:
            with self.assertRaises(roster_port.ClubReaderNotRegistered):
                roster_port.club_groups([1])
        finally:
            roster_port.register_club_reader(PasscheckClubReader())
