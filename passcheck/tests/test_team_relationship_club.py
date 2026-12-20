"""TeamRelationship partners must belong to the team's club (#3240).

The model cannot validate an M2M on ``clean()`` (the new partners are saved
after the instance), so the admin guard validates the submitted form; this
module covers the shared predicate it and any future write path use.
"""

from django.test import TestCase

from gamedays.tests.setup_factories.factories import ClubFactory, TeamFactory
from passcheck.models import partners_outside_club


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
        clubless = TeamFactory(name="Clubless Team")

        with self.assertNumQueries(0):
            assert partners_outside_club(clubless, [self.outside.pk]) == []
