"""The Club membership data migration from TeamRelationship groups (#3240)."""

import importlib

from django.apps import apps as django_apps
from django.test import TestCase

from gamedays.models import Club, Team
from gamedays.tests.setup_factories.factories import LeagueFactory, TeamFactory
from passcheck.models import TeamRelationship

MIGRATION = importlib.import_module(
    "passcheck.migrations.0014_club_membership_from_relationships"
)


class TestClubMembershipMigration(TestCase):
    # query-assertion-exempt: replays a data migration, not a runtime budget
    def test_a_relationship_group_becomes_one_club(self):
        adults = TeamFactory(name="Adults", description="Augsburg Centurions Herren")
        youth = TeamFactory(name="Youth", description="Augsburg Centurions U13")
        relationship = TeamRelationship.objects.create(
            team=adults, league=LeagueFactory()
        )
        relationship.additional_teams.add(youth)

        MIGRATION.club_membership_from_relationships(django_apps, None)

        club = Club.objects.get(name="Augsburg Centurions")
        assert club.slug == "augsburg-centurions"
        assert set(Team.objects.filter(club=club).values_list("pk", flat=True)) == {
            adults.pk,
            youth.pk,
        }

    # query-assertion-exempt: replays a data migration, not a runtime budget
    def test_chained_relationship_rows_form_one_club(self):
        a = TeamFactory(name="Chain A", description="Chain Club Herren")
        b = TeamFactory(name="Chain B", description="Chain Club Damen")
        c = TeamFactory(name="Chain C", description="Chain Club U13")
        one = TeamRelationship.objects.create(team=a, league=LeagueFactory())
        one.additional_teams.add(b)
        two = TeamRelationship.objects.create(team=b, league=LeagueFactory())
        two.additional_teams.add(c)

        MIGRATION.club_membership_from_relationships(django_apps, None)

        club = Club.objects.get(name="Chain Club")
        assert set(Team.objects.filter(club=club).values_list("pk", flat=True)) == {
            a.pk,
            b.pk,
            c.pk,
        }

    # query-assertion-exempt: replays a data migration, not a runtime budget
    def test_a_team_without_a_relationship_keeps_its_standalone_club(self):
        lonely = TeamFactory(name="Lonely", description="Lonely Team")
        club_id = lonely.club_id
        club_count = Club.objects.count()

        MIGRATION.club_membership_from_relationships(django_apps, None)

        lonely.refresh_from_db()
        assert lonely.club_id == club_id
        assert Club.objects.count() == club_count

    # query-assertion-exempt: replays a data migration, not a runtime budget
    def test_a_relationship_without_partners_invents_no_club(self):
        team = TeamFactory(name="Alone", description="Alone Team")
        club_id = team.club_id
        club_count = Club.objects.count()
        TeamRelationship.objects.create(team=team, league=LeagueFactory())

        MIGRATION.club_membership_from_relationships(django_apps, None)

        team.refresh_from_db()
        assert team.club_id == club_id
        assert Club.objects.count() == club_count

    # query-assertion-exempt: replays a data migration, not a runtime budget
    def test_the_name_falls_back_to_the_smallest_team_description(self):
        first = TeamFactory(name="First", description="Zulu")
        second = TeamFactory(name="Second", description="Alpha")
        relationship = TeamRelationship.objects.create(
            team=first, league=LeagueFactory()
        )
        relationship.additional_teams.add(second)

        MIGRATION.club_membership_from_relationships(django_apps, None)

        assert Club.objects.filter(name="Zulu").exists()

    # query-assertion-exempt: replays a data migration, not a runtime budget
    def test_names_and_slugs_stay_unique_across_groups(self):
        one_a = TeamFactory(name="OneA", description="Same Club U13")
        one_b = TeamFactory(name="OneB", description="Same Club U15")
        two_a = TeamFactory(name="TwoA", description="Same Club Damen")
        two_b = TeamFactory(name="TwoB", description="Same Club Herren")
        one = TeamRelationship.objects.create(team=one_a, league=LeagueFactory())
        one.additional_teams.add(one_b)
        two = TeamRelationship.objects.create(team=two_a, league=LeagueFactory())
        two.additional_teams.add(two_b)

        MIGRATION.club_membership_from_relationships(django_apps, None)

        clubs = [
            club
            for club in Club.objects.order_by("pk")
            if club.name == "Same Club" or club.name.startswith("Same Club (")
        ]
        assert len(clubs) == 2
        assert len({club.name for club in clubs}) == 2
        assert len({club.slug for club in clubs}) == 2
        assert clubs[0].name == "Same Club"
        assert clubs[1].name.startswith("Same Club (")

    # query-assertion-exempt: replays a data migration, not a runtime budget
    def test_the_reverse_clears_membership_and_clubs(self):
        team = TeamFactory(name="Reverse", description="Reverse Team")
        partner = TeamFactory(name="Reverse Partner", description="Reverse Team II")
        relationship = TeamRelationship.objects.create(
            team=team, league=LeagueFactory()
        )
        relationship.additional_teams.add(partner)
        MIGRATION.club_membership_from_relationships(django_apps, None)
        assert Club.objects.filter(name="Reverse Team").exists()

        from django.db import IntegrityError

        with self.assertRaises(IntegrityError):
            MIGRATION.clear_club_membership(django_apps, None)
