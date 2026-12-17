"""TeamRelationship.lower_teams: explicit lower-team partner data (Phase 11)."""

from django.test import TestCase

from gamedays.tests.setup_factories.factories import (
    LeagueFactory,
    SeasonFactory,
    TeamFactory,
)
from passcheck.models import TeamRelationship
from passcheck.service.club_reader import PasscheckClubReader


class TestTeamRelationshipLowerTeams(TestCase):
    # query-assertion-exempt: asserts the stored relation, not a budget
    def test_lower_teams_can_be_marked_and_read(self):
        league = LeagueFactory(name="Lower League")
        higher = TeamFactory(name="Higher Team")
        lower = TeamFactory(name="Lower Team")
        relationship = TeamRelationship.objects.create(team=higher, league=league)
        relationship.additional_teams.add(lower)
        relationship.lower_teams.add(lower)

        relationship.refresh_from_db()
        assert list(relationship.lower_teams.values_list("pk", flat=True)) == [lower.pk]

    # query-assertion-exempt: asserts club_groups ignores lower_teams, not a budget
    def test_club_groups_does_not_use_lower_teams(self):
        league = LeagueFactory(name="Lower League Club Reader")
        higher = TeamFactory(name="Higher Reader Team")
        lower = TeamFactory(name="Lower Reader Team")
        relationship = TeamRelationship.objects.create(team=higher, league=league)
        relationship.lower_teams.add(lower)

        groups = PasscheckClubReader().club_groups([higher.pk, lower.pk])

        assert groups == {higher.pk: higher.pk, lower.pk: lower.pk}

    # query-assertion-exempt: asserts club_groups keeps using additional_teams
    def test_club_groups_still_reads_additional_teams(self):
        league = LeagueFactory(name="Lower League Club Reader Pair")
        higher = TeamFactory(name="Higher Reader Team Pair")
        lower = TeamFactory(name="Lower Reader Team Pair")
        relationship = TeamRelationship.objects.create(team=higher, league=league)
        relationship.additional_teams.add(lower)

        groups = PasscheckClubReader().club_groups([higher.pk, lower.pk])

        assert groups[higher.pk] == groups[lower.pk]
