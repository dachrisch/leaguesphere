"""SG club membership in the officials team-name masking kernel (#3243)."""

from django.contrib.auth.models import User
from django.test import TestCase

from access.models import SYSTEM, Grant
from core.authz import Actor
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    TeamFactory,
)
from officials.service.name_masking import (
    _sg_clubs_by_team,
    kernel_reveals_teams,
)


class TestSGTeamNameMasking(TestCase):
    def setUp(self):
        self.club_a = ClubFactory(name="Mask Club A")
        self.club_b = ClubFactory(name="Mask Club B")
        self.other_club = ClubFactory(name="Mask Club C")
        self.sg = TeamFactory(name="Mask SG", description="Mask SG", is_sg=True)
        self.sg.sg_clubs.add(self.club_a, self.club_b)
        self.clubless = TeamFactory(name="Mask Clubless", description="Mask Clubless")
        self.manager = User.objects.create_user("mask-sg-manager")
        Grant.objects.grant(
            self.manager, preset="CLUB_MANAGER", club=self.club_a, by=SYSTEM
        )
        self.other_manager = User.objects.create_user("mask-sg-other")
        Grant.objects.grant(
            self.other_manager, preset="CLUB_MANAGER", club=self.other_club, by=SYSTEM
        )

    def test_sg_membership_is_loaded_in_one_query_only_with_sg_teams(self):
        with self.assertNumQueries(0):
            assert _sg_clubs_by_team([self.clubless]) is None
        with self.assertNumQueries(1):
            mapping = _sg_clubs_by_team([self.sg, self.clubless])
        assert mapping == {self.sg.pk: {self.club_a.pk, self.club_b.pk}}

    def test_member_club_manager_unmasks_sg_team_names_but_not_clubless_teams(self):
        mapping = {self.sg.pk: frozenset({self.club_a.pk, self.club_b.pk})}
        teams = [self.sg, self.clubless]
        with self.assertNumQueries(1):
            shown = kernel_reveals_teams(Actor(user=self.manager), teams, {}, mapping)
        assert shown == {self.sg.pk: True, self.clubless.pk: False}

        with self.assertNumQueries(1):
            shown = kernel_reveals_teams(
                Actor(user=self.other_manager), teams, {}, mapping
            )
        assert shown == {self.sg.pk: False, self.clubless.pk: False}

    def test_default_sg_map_keeps_non_sg_team_masking(self):
        team = TeamFactory(
            name="Mask Club Team",
            description="Mask Club Team",
            club=self.other_club,
        )
        with self.assertNumQueries(1):
            shown = kernel_reveals_teams(Actor(user=self.other_manager), [team], {})
        assert list(shown.values()) == [True]
