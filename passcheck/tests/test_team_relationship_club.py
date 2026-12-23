"""TeamRelationship partners must belong to the team's club (#3240).

The model cannot validate an M2M on ``clean()`` (the new partners are saved
after the instance), so the admin guard validates the submitted form; this
module covers the shared predicate it and any future write path use.
"""

from django.test import TestCase

from gamedays.models import Team
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    LeagueFactory,
    TeamFactory,
)
from passcheck.models import TeamRelationship, partners_outside_club


class TestPartnersOutsideClub(TestCase):
    def setUp(self):
        self.club = ClubFactory(name="Validation Club")
        self.team = TeamFactory(name="Main Team", club=self.club)
        self.inside = TeamFactory(name="Inside Team", club=self.club)
        self.outside = TeamFactory(name="Outside Team")

    def test_a_partner_of_the_same_club_is_inside(self):
        with self.assertNumQueries(1):
            assert partners_outside_club(self.team, [self.inside.pk]) == []

    def test_an_unassigned_partner_is_outside(self):
        with self.assertNumQueries(1):
            assert partners_outside_club(self.team, [self.outside.pk]) == [
                self.outside.pk
            ]

    def test_a_team_without_a_club_skips_the_check(self):
        clubless = Team(name="Clubless Team", description="Clubless Team", location="x")

        with self.assertNumQueries(0):
            assert partners_outside_club(clubless, [self.outside.pk]) == []


class TestTeamRelationshipAdminForm(TestCase):
    def setUp(self):
        from passcheck.admin import TeamRelationshipAdminForm

        self.form_class = TeamRelationshipAdminForm
        self.club = ClubFactory(name="Admin Club")
        self.team = TeamFactory(name="Admin Main", club=self.club)
        self.inside = TeamFactory(name="Admin Inside", club=self.club)
        self.outside = TeamFactory(name="Admin Outside")
        self.league = LeagueFactory()
        self.relationship = TeamRelationship.objects.create(
            team=self.team, league=self.league
        )

    def data(self, partner):
        return {
            "team": self.team.pk,
            "league": self.league.pk,
            "additional_teams": [partner.pk],
            "lower_teams": [],
        }

    # query-assertion-exempt: validation outcome, not a query budget
    def test_the_admin_form_accepts_a_club_partner(self):
        form = self.form_class(data=self.data(self.inside), instance=self.relationship)

        assert form.is_valid(), form.errors

    # query-assertion-exempt: validation outcome, not a query budget
    def test_the_admin_form_without_a_team_skips_the_club_check(self):
        form = self.form_class(
            data={
                "team": "",
                "league": self.league.pk,
                "additional_teams": [self.outside.pk],
                "lower_teams": [],
            },
            instance=self.relationship,
        )

        assert not form.is_valid()
        assert "team" in form.errors
        assert "additional_teams" not in form.errors

    # query-assertion-exempt: validation outcome, not a query budget
    def test_the_admin_form_refuses_a_foreign_partner(self):
        form = self.form_class(data=self.data(self.outside), instance=self.relationship)

        assert not form.is_valid()
        assert "additional_teams" in form.errors
