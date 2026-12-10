"""R2-2: ``REFEREE`` from ``Official.user`` and ``PLAYER`` from ``Person.user`` (D11).

The links load in the same single query as the grants (R54/D48) and only with
``AUTHZ_OFFICIAL_LINK`` on; with the flag off the kernel is today's.
"""

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from access.models import SYSTEM, Grant
from access.policy import can, derived_roles, grants_for, linked_official_id
from access.tests.world import World
from core.authz import Actor
from core.authz.actor import _NoCache
from gamedays.models import Person


class IdentityLinksTest(TestCase):
    def setUp(self):
        self.w = World()
        self.user = User.objects.create_user("referee_account")

    def _link_official(self):
        self.w.official.user = self.user
        self.w.official.save(update_fields=["user"])

    def _link_person(self):
        Person.objects.create(first_name="P", last_name="L", user=self.user)

    @override_settings(AUTHZ_OFFICIAL_LINK=True)
    def test_grants_and_both_links_load_in_one_query(self):
        self._link_official()
        self._link_person()
        Grant.objects.grant(self.user, preset="SCOREKEEPER", team=self.w.x, by=SYSTEM)
        Grant.objects.grant(self.user, action="roster.read", team=self.w.y, by=SYSTEM)
        actor = Actor(user=self.user)

        with self.assertNumQueries(1):
            held = grants_for(actor)
            assert linked_official_id(actor) == self.w.official.pk
            assert derived_roles(actor) == {"REFEREE", "PLAYER"}

        assert sorted(h.team_id for h in held) == [self.w.x.pk, self.w.y.pk]

    @override_settings(AUTHZ_OFFICIAL_LINK=True)
    def test_a_user_without_grants_or_links_derives_nothing(self):
        actor = Actor(user=self.user)

        with self.assertNumQueries(1):
            assert grants_for(actor) == ()
            assert linked_official_id(actor) is None
            assert derived_roles(actor) == frozenset()

    @override_settings(AUTHZ_OFFICIAL_LINK=False)
    def test_with_the_flag_off_links_are_ignored(self):
        self._link_official()
        self._link_person()
        actor = Actor(user=self.user)

        with self.assertNumQueries(1):
            assert linked_official_id(actor) is None
            assert derived_roles(actor) == frozenset()

    @override_settings(AUTHZ_OFFICIAL_LINK=True)
    def test_an_actor_whose_cache_keeps_nothing_still_derives_its_roles(self):
        # the _NoCache contract: callers use what was computed, never read back
        self._link_official()
        actor = Actor(user=self.user, cache=_NoCache())

        with self.assertNumQueries(2):
            assert linked_official_id(actor) == self.w.official.pk
            assert derived_roles(actor) == {"REFEREE"}

    @override_settings(AUTHZ_OFFICIAL_LINK=False)
    def test_a_moodle_session_official_is_a_referee_without_a_query(self):
        actor = Actor(official_id=self.w.official.pk)

        with self.assertNumQueries(0):
            assert derived_roles(actor) == {"REFEREE"}

    @override_settings(AUTHZ_OFFICIAL_LINK=True)
    def test_linked_user_scores_on_the_gameday_their_official_signed_up_for(self):
        w = self.w
        w.signup(w.gd)
        self._link_official()

        # the grants+links query, then the signup lookup (cached per gameday)
        with self.assertNumQueries(2):
            assert can(Actor(user=self.user), "game.score", w.g1)
        with self.assertNumQueries(2):
            assert not can(Actor(user=self.user), "game.score", w.g_other)

    @override_settings(AUTHZ_OFFICIAL_LINK=False)
    def test_with_the_flag_off_a_linked_user_is_no_referee(self):
        w = self.w
        w.signup(w.gd)
        self._link_official()

        with self.assertNumQueries(1):
            assert not can(Actor(user=self.user), "game.score", w.g1)

    @override_settings(AUTHZ_OFFICIAL_LINK=True)
    def test_an_unlinked_user_is_no_referee(self):
        w = self.w
        w.signup(w.gd)

        with self.assertNumQueries(1):
            assert not can(Actor(user=self.user), "game.score", w.g1)
