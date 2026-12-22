"""Spielgemeinschaft (SG) Verein exclusion in the club reader (#3243)."""

from django.test import TestCase

from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    SeasonFactory,
    TeamFactory,
)
from passcheck.service.club_reader import PasscheckClubReader


class TestSGClubGroups(TestCase):
    def setUp(self):
        self.season = SeasonFactory(name="SG Groups Season")
        self.club_a = ClubFactory(name="Groups A")
        self.club_b = ClubFactory(name="Groups B")
        self.team_a = TeamFactory(
            name="Groups Team A", description="Groups Team A", club=self.club_a
        )
        self.team_b = TeamFactory(
            name="Groups Team B", description="Groups Team B", club=self.club_b
        )
        self.sg = TeamFactory(name="Groups SG", description="Groups SG", is_sg=True)
        self.sg.sg_clubs.add(self.club_a, self.club_b)

    def test_sg_membership_never_merges_member_clubs(self):
        with self.assertNumQueries(1):
            groups = PasscheckClubReader().club_groups(
                [self.team_a.pk, self.team_b.pk, self.sg.pk]
            )
        assert (
            len({groups[self.team_a.pk], groups[self.team_b.pk], groups[self.sg.pk]})
            == 3
        )
        assert groups[self.sg.pk] == self.sg.pk
        assert groups.club_by_team[self.sg.pk] is None
        assert groups.sg_clubs == {self.sg.pk: {self.club_a.pk, self.club_b.pk}}

    def test_sg_without_member_clubs_is_its_own_group(self):
        bare = TeamFactory(name="Bare SG", description="Bare SG", is_sg=True)
        with self.assertNumQueries(1):
            groups = PasscheckClubReader().club_groups([bare.pk])
        assert groups[bare.pk] == bare.pk
        assert groups.sg_clubs == {}
