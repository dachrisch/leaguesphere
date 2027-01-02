"""Association-scoped officials consumers under the officials shard (#3555)."""

from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase

from access.models import SYSTEM, Grant
from core.authz import Actor
from gamedays.models import Association, Club, League, Team
from officials.models import Official
from officials.service.name_masking import (
    GameRef,
    _association_scope,
    kernel_reveals,
    kernel_reveals_teams,
)
from officials.service.visibility import signup_q


class AssociationOfficialsConsumerTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.association = Association.objects.create(abbr="AFVD", name="AFVD")
        cls.club = Club.objects.create(name="Spatzen", association=cls.association)
        cls.team = Team.objects.create(
            name="Spatzen",
            description="Spatzen",
            location="x",
            club=cls.club,
            association=cls.association,
        )
        cls.league = League.objects.create(name="DFFL", association=cls.association)
        cls.other_league = League.objects.create(name="Other")
        cls.official = Official.objects.create(
            first_name="Anna", last_name="Muster", team=cls.team
        )
        cls.user = User.objects.create_user("afvd-admin")
        Grant.objects.grant(
            cls.user,
            preset="ASSOCIATION_ADMIN",
            association=cls.association,
            by=SYSTEM,
        )

    def test_masking_and_signup_scope_cover_association_paths(self):
        actor = Actor(user=self.user)
        game = GameRef(
            game_id=999,
            gameday_id=999,
            gameday_date=date.today(),
            league_id=self.league.pk,
            officiating_team_id=self.team.pk,
        )
        with self.assertNumQueries(4):
            first = kernel_reveals(actor, [game])
        assert first == {999: True}
        with self.assertNumQueries(1):
            second = kernel_reveals(actor, [game])
        assert second == {999: True}
        with self.assertNumQueries(1):
            assert kernel_reveals_teams(actor, [self.team], {}) == {self.team.pk: True}
        with self.assertNumQueries(0):
            q = signup_q(actor)
        assert "gameday__league__association_id__in" in str(q)

    def test_association_scope_is_cached_per_actor(self):
        actor = Actor(user=self.user)
        with self.assertNumQueries(2):
            first = _association_scope(actor, frozenset({self.association.pk}))
        assert first == ({self.league.pk}, {self.team.pk})
        with self.assertNumQueries(0):
            second = _association_scope(actor, frozenset({self.association.pk}))
        assert second == first
