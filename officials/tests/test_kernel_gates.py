"""R3-6: self-service, import and ``offd`` through the kernel.

Every area starts *off*: the legacy checks decide and nothing changes. These
tests pin that, and what each catalogue action allows once its area is *on*:
``officials.manage`` (the officials department, D13), ``officials.assign`` (the
league admin removes a signup, D30) and ``game.assign_officials`` (a game's
``GameOfficial`` rows).
"""

from unittest import mock

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from access import shadow
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON, SHADOW, Actor, can
from gamedays.models import GameOfficial
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.constants import MOODLE_LOGGED_IN_USER, MOODLE_REMEMBER_COOKIE
from officials.models import OfficialGamedaySignup
from officials.service.remember_me import RememberMeService
from officials.urls import (
    OFFICIALS_GAMEOFFICIAL_IMPORT_UPLOAD,
    OFFICIALS_MOODLE_REPORT,
    OFFICIALS_SELF_SERVICE_CLAIM,
    OFFICIALS_SELF_SERVICE_UNASSIGN,
    OFFICIALS_SIGN_UP_CANCEL_FOR_GAMEDAY,
    OFFICIALS_SIGN_UP_LIST,
    OFFICIALS_SIGN_UP_REMOVE,
)


class _Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.staff = User.objects.create_user("staff", is_staff=True)
        cls.oc = cls.w.user_with("oc", preset="OFFICIALS_COORDINATOR").user
        cls.la = cls.w.user_with("la", preset="LEAGUE_ADMIN", league=cls.w.a).user
        cls.la_b = cls.w.user_with("la_b", preset="LEAGUE_ADMIN", league=cls.w.b).user
        cls.offd = User.objects.create_user("offd")

    def setUp(self):
        shadow.flush()
        self.client = Client()

    def get(self, user, url, queries):
        if user is not None:
            self.client.force_login(user)
        pin_request_path_caches()
        with self.assertNumQueries(queries):
            return self.client.get(url)

    def post(self, user, url, queries, data=None):
        if user is not None:
            self.client.force_login(user)
        pin_request_path_caches()
        with self.assertNumQueries(queries):
            return self.client.post(url, data or {})


class TestSignupRemove(_Base):
    """The league admin of the gameday's league removes a signup (D30)."""

    def setUp(self):
        super().setUp()
        self.signup = self.w.signup(self.w.gd)
        self.url = reverse(
            OFFICIALS_SIGN_UP_REMOVE,
            kwargs={"gameday": self.w.gd.pk, "official": self.w.official.pk},
        )

    def referee_scores(self) -> bool:
        # a fresh actor: the next request after the removal
        return can(Actor(official_id=self.w.official.pk), "game.score", self.w.g1)

    def signed_up(self) -> bool:
        return OfficialGamedaySignup.objects.filter(pk=self.signup.pk).exists()

    def test_get_is_405(self):
        # the action is decided before the method: gameday, rollout rows,
        # session, user
        assert self.get(self.staff, self.url, 4).status_code == 405
        assert self.signed_up()

    def test_removing_the_signup_ends_the_referees_rights(self):
        with self.assertNumQueries(1):  # the signup with its licence
            assert self.referee_scores() is True
        # gameday, rollout rows, session, user, the delete
        response = self.post(self.staff, self.url, 5)
        assert response.status_code == 302
        assert response["Location"] == reverse(
            "league-gameday-detail", args=[self.w.gd.pk]
        )
        assert not self.signed_up()
        with self.assertNumQueries(1):
            assert self.referee_scores() is False

    def test_league_admin_is_refused_while_off(self):
        # session, user, rollout rows, gameday, the 403 page's menu
        assert self.post(self.la, self.url, 5).status_code == 403
        assert self.signed_up()

    def test_league_admin_of_the_gamedays_league_removes_once_on(self):
        set_rollout(league=self.w.a, area="officials", mode=ON)
        # gameday, rollout rows, session, user, grants, the delete
        assert self.post(self.la, self.url, 6).status_code == 302
        assert not self.signed_up()

    def test_league_admin_of_another_league_is_refused_once_on(self):
        set_rollout(league="all", area="officials", mode=ON)
        # session, user, rollout rows, gameday, grants, the 403 page's menu
        assert self.post(self.la_b, self.url, 6).status_code == 403
        assert self.signed_up()

    def test_anonymous_goes_to_the_login(self):
        response = self.post(None, self.url, 2)  # rollout rows, gameday
        assert response.status_code == 302
        assert "next=" in response["Location"]
        assert self.signed_up()

    def test_unknown_gameday_is_404(self):
        url = reverse(
            OFFICIALS_SIGN_UP_REMOVE,
            kwargs={"gameday": 999999, "official": self.w.official.pk},
        )
        # session, user, gameday, the 404 page's menu
        assert self.post(self.staff, url, 4).status_code == 404


@mock.patch("officials.views.MoodleService")
class TestOfficialsDepartment(_Base):
    """``officials.manage`` replaces the ``offd`` username (D13)."""

    url = reverse(OFFICIALS_MOODLE_REPORT) + "?ids="

    def report(self, user, queries):
        return self.get(user, self.url, queries)

    def test_off_keeps_staff_and_offd(self, moodle):
        moodle.return_value.update_licenses.return_value = ({}, "0s")
        # rollout rows, session, user, the page's league menu
        assert self.report(self.staff, 4).status_code == 200
        assert self.report(self.offd, 4).status_code == 200
        # + the 403 page's menu
        assert self.report(self.oc, 4).status_code == 403

    def test_on_the_coordinator_and_not_the_username(self, moodle):
        moodle.return_value.update_licenses.return_value = ({}, "0s")
        set_rollout(league="all", area="officials-dept", mode=ON)
        # rollout rows, session, user, grants, the page's league menu
        assert self.report(self.oc, 5).status_code == 200
        # + the 403 page's menu
        assert self.report(self.offd, 5).status_code == 403
        assert self.report(self.staff, 5).status_code == 403

    def test_import_is_officials_manage(self, moodle):
        url = reverse(OFFICIALS_GAMEOFFICIAL_IMPORT_UPLOAD)
        # session, user, rollout rows, the 403 page's menu
        assert self.get(self.oc, url, 4).status_code == 403
        set_rollout(league="all", area="officials-dept", mode=ON)
        # rollout rows, session, user, grants, the page's league menu
        assert self.get(self.oc, url, 5).status_code == 200
        # the anonymous: rollout rows, then the login
        self.client.logout()
        assert self.get(None, url, 1).status_code == 302


class TestGameOfficialRows(_Base):
    """A ``GameOfficial`` row: also ``game.assign_officials`` on its game."""

    def setUp(self):
        super().setUp()
        self.row = GameOfficial.objects.create(
            gameinfo=self.w.g1,
            official=self.w.official,
            name="R Ef",
            position="Referee",
        )
        self.url = reverse(OFFICIALS_SELF_SERVICE_UNASSIGN, kwargs={"pk": self.row.pk})

    def assigned(self) -> bool:
        self.row.refresh_from_db()
        return self.row.official_id is not None

    def test_off_the_league_admin_goes_to_the_moodle_login(self):
        # session, user, rollout rows (scoring is off: the row is never loaded)
        response = self.post(self.la, self.url, 3)
        assert response.status_code == 302
        assert reverse("view-officials-moodle-login") in response["Location"]
        assert self.assigned()

    def test_on_the_league_admin_of_the_games_league_unassigns(self):
        set_rollout(league=self.w.a, area="scoring", mode=ON)
        # session, user, rollout rows, grants, the row's game, the row, update,
        # the scope lookup and the analytics insert
        response = self.post(self.la, self.url, 9)
        assert response.status_code == 302
        assert not self.assigned()

    def test_on_another_leagues_admin_is_refused(self):
        set_rollout(league="all", area="scoring", mode=ON)
        # session, user, rollout rows, grants, the row's game
        response = self.post(self.la_b, self.url, 5)
        assert reverse("view-officials-moodle-login") in response["Location"]
        assert self.assigned()

    def test_shadow_counts_each_decision_once(self):
        set_rollout(league="all", area="all", mode=SHADOW)
        claim = reverse(OFFICIALS_SELF_SERVICE_CLAIM, kwargs={"pk": self.row.pk})
        self.client.force_login(self.staff)
        pin_request_path_caches()
        with self.assertLogs("authz.shadow", "WARNING") as logs:
            # session, user, rollout rows, grants, the row, its game, the two
            # team names, the league menu, the gameday
            with self.assertNumQueries(10):
                assert self.client.get(claim).status_code == 200
        manage = [line for line in logs.output if "action=officials.manage" in line]
        assert len(manage) == 1, logs.output


class TestCookieOnlyReferee(_Base):
    """A referee holding only the remember-me cookie is not sent to the login."""

    def test_cancel_with_the_cookie_alone(self):
        self.w.signup(self.w.gd)
        self.client.cookies[MOODLE_REMEMBER_COOKIE] = RememberMeService.issue(
            self.w.official.pk
        )
        url = reverse(
            OFFICIALS_SIGN_UP_CANCEL_FOR_GAMEDAY, kwargs={"gameday": self.w.gd.pk}
        )
        pin_request_path_caches()
        # token lookup and rotation, the new session (4), the delete, the
        # session save (3)
        with self.assertNumQueries(10):
            response = self.client.post(url)
        assert response["Location"] == reverse(OFFICIALS_SIGN_UP_LIST)
        assert not OfficialGamedaySignup.objects.filter(
            gameday=self.w.gd, official=self.w.official
        ).exists()
        assert MOODLE_REMEMBER_COOKIE in response.cookies
        assert self.client.session[MOODLE_LOGGED_IN_USER] == self.w.official.pk


@override_settings(AUTHZ_CONTEXT=True)
class TestReviewFindings(_Base):
    """The department's pages ignore the active league; a signed-up referee
    still claims their own row once ``scoring`` is on."""

    def test_league_admin_with_an_active_league_is_refused(self):
        set_rollout(league="all", area="officials-dept", mode=ON)
        self.client.force_login(self.la)
        session = self.client.session
        session["active_league"] = self.w.a.pk
        session.save()
        url = reverse(OFFICIALS_GAMEOFFICIAL_IMPORT_UPLOAD)
        pin_request_path_caches()
        # session, user, rollout rows, grants, the 403 page's menu, and the
        # denial audit after the response (R4-5): savepoint, insert, release
        with self.assertNumQueries(8):
            assert self.client.get(url).status_code == 403

    def test_signed_up_referee_claims_own_row_when_on(self):
        self.w.signup(self.w.gd)
        set_rollout(league=self.w.a, area="scoring", mode=ON)
        row = GameOfficial.objects.create(
            gameinfo=self.w.g1, official=None, name="R Ef", position="Referee"
        )
        session = self.client.session
        session[MOODLE_LOGGED_IN_USER] = self.w.official.pk
        session.save()
        url = reverse(OFFICIALS_SELF_SERVICE_CLAIM, kwargs={"pk": row.pk})
        pin_request_path_caches()
        # session, the row, the target official (the session's), the claim:
        # no grant without a user, so no rollout lookup; the claim also does
        # the scope lookup and the analytics insert
        with self.assertNumQueries(6):
            response = self.client.post(url)
        assert response.status_code == 302
        row.refresh_from_db()
        assert row.official_id == self.w.official.pk

    def test_signed_up_referee_cannot_claim_another_referees_row_when_on(self):
        # game.assign_officials on the game does not replace the typed-name
        # proof: binding a row to an identity stays proof or officials.manage
        self.w.signup(self.w.gd)
        set_rollout(league=self.w.a, area="scoring", mode=ON)
        row = GameOfficial.objects.create(
            gameinfo=self.w.g1, official=None, name="Max Other", position="Referee"
        )
        session = self.client.session
        session[MOODLE_LOGGED_IN_USER] = self.w.official.pk
        session.save()
        url = reverse(OFFICIALS_SELF_SERVICE_CLAIM, kwargs={"pk": row.pk})
        pin_request_path_caches()
        # session, the row, the target official (the session's, not the posted),
        # the scope lookup and the blocked analytics insert
        with self.assertNumQueries(5):
            response = self.client.post(url, {"official_id": self.w.official.pk})
        assert response.status_code == 302
        row.refresh_from_db()
        assert row.official_id is None
