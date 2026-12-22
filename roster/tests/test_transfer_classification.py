"""§59 classification: same Verein + upward = no transfer (plan Phase 4)."""

from django.test import SimpleTestCase, TestCase

from gamedays.models import Club, Person, SeasonLeagueTeam, Team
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
        club = Club.objects.create(name="Shared Club")
        Team.objects.filter(pk__in=[self.source.pk, self.target.pk]).update(club=club)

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
        self.same_club()
        rule = EligibilityRule.objects.create(
            league=self.higher, max_gamedays=3, minimum_player_strength=0
        )
        rule.eligible_in.add(self.higher)
        with self.assertNumQueries(6):
            is_transfer, _ = TransferClassifier.classify(self.row, self.target)
        assert is_transfer is True

    def test_a_chained_verein_is_one_club_for_the_ends(self):
        # The old reader loaded only relationship rows touching a requested id,
        # so a 1-2-3-4 chain split when only 1 and 4 were asked for. Club
        # membership is transitive by design, so the ends now share a group.
        middle_one = TeamFactory(name="Chain Middle One")
        middle_two = TeamFactory(name="Chain Middle Two")
        club = Club.objects.create(name="Chained Club")
        Team.objects.filter(
            pk__in=[self.source.pk, middle_one.pk, middle_two.pk, self.target.pk]
        ).update(club=club)
        one = TeamRelationship.objects.create(team=self.source, league=self.lower)
        one.additional_teams.add(middle_one)
        two = TeamRelationship.objects.create(team=middle_one, league=self.lower)
        two.additional_teams.add(middle_two)
        three = TeamRelationship.objects.create(team=middle_two, league=self.lower)
        three.additional_teams.add(self.target)
        self.upward()
        with self.assertNumQueries(6):
            is_transfer, reason = TransferClassifier.classify(self.row, self.target)
        assert is_transfer is False
        assert "§59" in reason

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
    def test_a_team_without_club_keeps_separate_groups(self):
        from core.roster_port import club_groups

        first = TeamFactory(name="Lonely One")
        second = TeamFactory(name="Lonely Two")
        TeamRelationship.objects.create(team=first, league=LeagueFactory())
        with self.assertNumQueries(1):
            groups = club_groups([first.pk, second.pk])
        assert groups[first.pk] == first.pk
        assert groups[second.pk] == second.pk

    def test_a_club_group_resolves_to_the_smallest_id(self):
        from core.roster_port import club_groups

        first = TeamFactory(name="Chain First")
        second = TeamFactory(name="Chain Second")
        third = TeamFactory(name="Chain Third")
        club = Club.objects.create(name="Chain Club")
        Team.objects.filter(pk__in=[first.pk, second.pk, third.pk]).update(club=club)
        with self.assertNumQueries(1):
            groups = club_groups([first.pk, second.pk, third.pk])
        smallest = min(first.pk, second.pk, third.pk)
        assert groups == {
            first.pk: smallest,
            second.pk: smallest,
            third.pk: smallest,
        }

    def test_club_membership_is_the_source_of_truth_not_the_relationship(self):
        from core.roster_port import club_groups

        relationship_team = TeamFactory(name="Relationship Team")
        partner = TeamFactory(name="Relationship Partner")
        relationship = TeamRelationship.objects.create(
            team=relationship_team, league=LeagueFactory()
        )
        relationship.additional_teams.add(partner)
        club = Club.objects.create(name="Partner Club")
        Team.objects.filter(pk=partner.pk).update(club=club)
        with self.assertNumQueries(1):
            groups = club_groups([relationship_team.pk, partner.pk])
        # the relationship alone no longer groups: the partner's club does
        assert groups[relationship_team.pk] != groups[partner.pk]
        Team.objects.filter(pk=relationship_team.pk).update(club=club)
        with self.assertNumQueries(1):
            groups = club_groups([relationship_team.pk, partner.pk])
        assert groups[relationship_team.pk] == groups[partner.pk]


class TestClubReaderGrouping(SimpleTestCase):
    def test_teams_of_one_club_share_the_smallest_team_id(self):
        from passcheck.service.club_reader import group_by_club

        groups = group_by_club([7, 3, 9], {3: 5, 7: 5, 9: 5})
        assert groups == {3: 3, 7: 3, 9: 3}

    def test_a_club_id_never_collides_with_an_unrelated_team_id(self):
        from passcheck.service.club_reader import group_by_club

        # team 2 is in club 2, team 5 has no club: the internal keys differ,
        # even though the club id equals an unrelated team id
        groups = group_by_club([2, 5], {2: 2})
        assert groups == {2: 2, 5: 5}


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
