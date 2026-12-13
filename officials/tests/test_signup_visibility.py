"""Who sees whose gameday signups (R5-3; R37, R49, D12).

A signup is personal data and, under D30, a grant: the referee sees their own
signup, the officials department (platform ``officials.manage``) every league's,
a league admin the signups of their own league's gamedays. The gameday's count
and limit stay visible to whoever may open the list - they are the fullness of
the page, not personal data.

Everything is gated on the ``visibility`` area (D33): *off* keeps today's page,
*shadow* keeps it and records the comparison, *on* applies the rule.
"""

from http import HTTPStatus

from django.contrib.auth.models import AnonymousUser, User
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse

from access import shadow
from access.actions import ACTION_AREA
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON, SHADOW, Actor
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.constants import MOODLE_LOGGED_IN_USER
from officials.models import Official, OfficialGamedaySignup
from officials.service.signup_service import OfficialSignupService
from officials.service.visibility import VISIBILITY_ACTION, signup_actor

SIGN_UP_LIST_URL = reverse("view-officials-sign-up-list")


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = w = World()
        # the referee of the world's league-A gameday has a colleague there
        cls.mine = w.signup(w.gd).official
        cls.colleague = Official.objects.create(
            first_name="Col", last_name="League", team=w.x
        )
        OfficialGamedaySignup.objects.create(gameday=w.gd, official=cls.colleague)
        # a signup on league B's gameday: another tenant's list entry
        cls.foreign = Official.objects.create(
            first_name="For", last_name="Eign", team=w.z
        )
        OfficialGamedaySignup.objects.create(gameday=w.gd_b, official=cls.foreign)
        cls.oc = w.user_with("oc", preset="OFFICIALS_COORDINATOR").user
        cls.la = w.user_with("la", preset="LEAGUE_ADMIN", league=w.a).user
        cls.la_b = w.user_with("la_b", preset="LEAGUE_ADMIN", league=w.b).user

    def setUp(self):
        pin_request_path_caches()
        shadow.flush()

    def set_mode(self, mode, league="all"):
        set_rollout(league=league, area="visibility", mode=mode)
        pin_request_path_caches()

    def referee(self):
        """The Moodle-only referee's actor: an official, no Django user (D16)."""
        return Actor(user=AnonymousUser(), official_id=self.mine.pk)

    def data(self, actor, official=None):
        return OfficialSignupService.get_signup_data(
            (official or self.mine).pk, None, actor=actor
        )

    @staticmethod
    def pks(data, gameday):
        row = next(r for r in data["gamedays"] if int(r["pk"]) == gameday.pk)
        return {official["pk"] for official in row["officials"]}


class TestTheRule(Base):
    """``visible_to`` is the rule, independent of the switch."""

    def test_a_referee_sees_their_own_signup_only(self):
        with self.assertNumQueries(1):
            rows = OfficialGamedaySignup.objects.visible_to(self.referee())
            assert list(rows.values_list("official_id", flat=True)) == [self.mine.pk]

    def test_the_department_sees_every_league(self):
        with self.assertNumQueries(2):  # the grants, then the rows
            rows = OfficialGamedaySignup.objects.visible_to(Actor(user=self.oc))
            assert rows.count() == 3

    def test_a_league_admin_sees_their_own_leagues_signups(self):
        with self.assertNumQueries(2):
            rows = OfficialGamedaySignup.objects.visible_to(Actor(user=self.la))
            assert set(rows.values_list("official_id", flat=True)) == {
                self.mine.pk,
                self.colleague.pk,
            }

    def test_another_leagues_admin_sees_only_their_own(self):
        with self.assertNumQueries(2):
            rows = OfficialGamedaySignup.objects.visible_to(Actor(user=self.la_b))
            assert list(rows.values_list("official_id", flat=True)) == [self.foreign.pk]

    def test_a_user_without_a_grant_or_an_official_sees_nothing(self):
        nobody = User.objects.create_user("nobody")
        with self.assertNumQueries(1):  # no grants: one query
            rows = OfficialGamedaySignup.objects.visible_to(Actor(user=nobody))
            assert rows.count() == 0

    def test_the_probe_is_the_visibility_area(self):
        """Pinned: the row's area is `visibility`, so a catalogue move fails."""
        assert ACTION_AREA[VISIBILITY_ACTION] == "visibility"


class TestSignupActor(Base):
    def request(self, user):
        request = RequestFactory().get("/")
        request.user = user
        request.session = {}
        return request

    def test_the_moodle_session_is_the_actor_official(self):
        request = self.request(AnonymousUser())
        request.session[MOODLE_LOGGED_IN_USER] = self.mine.pk
        assert signup_actor(request).official_id == self.mine.pk

    def test_an_actor_that_already_carries_its_official_is_used_as_is(self):
        """``access.middleware``'s actor (``AUTHZ_CONTEXT`` on) already has it."""
        request = self.request(AnonymousUser())
        actor = Actor(official_id=self.mine.pk)
        request._authz_view_bound = (actor, None)
        assert signup_actor(request) is actor

    def test_the_linked_official_counts_only_with_the_link_flag_on(self):
        user = User.objects.create_user("linked")
        Official.objects.filter(pk=self.mine.pk).update(user=user)
        with override_settings(AUTHZ_OFFICIAL_LINK=True):
            with self.assertNumQueries(1):  # the linked official
                assert signup_actor(self.request(user)).official_id == self.mine.pk
        with override_settings(AUTHZ_OFFICIAL_LINK=False):
            assert signup_actor(self.request(user)).official_id is None


class TestOff(Base):
    def test_todays_page_lists_every_signed_up_official(self):
        with self.assertNumQueries(2):  # the gamedays, the switch rows
            data = self.data(self.referee())
        assert self.pks(data, self.w.gd) == {self.mine.pk, self.colleague.pk}
        assert self.pks(data, self.w.gd_b) == {self.foreign.pk}

    def test_without_an_actor_the_page_is_unchanged(self):
        """A caller that passes no actor (a legacy call site) pays nothing."""
        with self.assertNumQueries(1):  # the gamedays, no switch lookup
            data = OfficialSignupService.get_signup_data(self.mine.pk, None)
        assert self.pks(data, self.w.gd_b) == {self.foreign.pk}

    def test_an_anonymous_actor_gets_todays_list(self):
        with self.assertNumQueries(1):  # no switch lookup for no actor
            data = self.data(Actor())
        assert self.pks(data, self.w.gd) == {self.mine.pk, self.colleague.pk}


class TestOn(Base):
    def test_a_referee_sees_their_own_signup_only(self):
        self.set_mode(ON)
        with self.assertNumQueries(
            3
        ):  # the gamedays, the switch rows, the page's signups
            data = self.data(self.referee())
        assert self.pks(data, self.w.gd) == {self.mine.pk}
        assert self.pks(data, self.w.gd_b) == set()

    def test_the_count_and_limit_stay_visible(self):
        """Fullness is not personal data: the referee still sees 2."""
        self.set_mode(ON)
        data = self.data(self.referee())
        row = next(r for r in data["gamedays"] if int(r["pk"]) == self.w.gd.pk)
        assert row["count_signup"] == 2
        assert row["has_signed_up"] is True

    def test_the_department_sees_every_league(self):
        self.set_mode(ON)
        data = self.data(Actor(user=self.oc))
        assert self.pks(data, self.w.gd) == {self.mine.pk, self.colleague.pk}
        assert self.pks(data, self.w.gd_b) == {self.foreign.pk}

    def test_a_league_admin_sees_their_leagues_signups(self):
        self.set_mode(ON)
        data = self.data(Actor(user=self.la))
        assert self.pks(data, self.w.gd) == {self.mine.pk, self.colleague.pk}
        assert self.pks(data, self.w.gd_b) == set()

    def test_a_page_with_one_league_on_and_one_off(self):
        """The switch is per league (D33): B keeps today's row in the same page."""
        self.set_mode(ON, league=self.w.a)
        data = self.data(self.referee())
        assert self.pks(data, self.w.gd) == {self.mine.pk}
        assert self.pks(data, self.w.gd_b) == {self.foreign.pk}

    def test_another_leagues_admin_sees_none_of_them(self):
        self.set_mode(ON)
        data = self.data(Actor(user=self.la_b))
        assert self.pks(data, self.w.gd) == set()
        assert self.pks(data, self.w.gd_b) == {self.foreign.pk}


class TestShadow(Base):
    def test_shadow_keeps_the_page_and_records_the_narrowing(self):
        self.set_mode(SHADOW)
        with self.assertNumQueries(3):
            with self.assertLogs("authz.shadow", "WARNING") as logs:
                data = self.data(self.referee())
        assert self.pks(data, self.w.gd) == {self.mine.pk, self.colleague.pk}
        assert any("kind=narrowing" in line for line in logs.output)
        assert any("area=visibility" in line for line in logs.output)


class TestThePage(Base):
    """The view hands the request's actor (and its acting official) to the rule."""

    def client_as(self, user, official):
        client = Client()
        client.force_login(user)
        session = client.session
        session[MOODLE_LOGGED_IN_USER] = official.pk
        session.save()
        return client

    def badge(self, official):
        return f"/officials/profile/{official.pk}/license/"

    def test_a_referee_sees_only_their_own_badge(self):
        self.set_mode(ON)
        page = self.client_as(_user(), self.mine)
        with self.assertNumQueries(11):
            content = page.get(SIGN_UP_LIST_URL).content.decode()
        assert self.badge(self.mine) in content
        assert self.badge(self.colleague) not in content

    def test_off_keeps_the_colleagues_badge(self):
        page = self.client_as(_user(), self.mine)
        with self.assertNumQueries(9):
            content = page.get(SIGN_UP_LIST_URL).content.decode()
        assert self.badge(self.colleague) in content
        assert self.badge(self.foreign) in content


def _user():
    return User.objects.create_user("referee")
