"""The gamedays choke points ask ``decide()`` (R2-5).

*Off* (every area today): the legacy answer, for one extra cached query (the
rollout rows). *Shadow*: the legacy answer, and the kernel's is compared and
logged. *On*: the kernel decides; the game write path is the one place where
this PR already refuses in *on* (a 403 next to the device lock).
"""

from http import HTTPStatus
from types import SimpleNamespace

from django.contrib.auth.models import AnonymousUser, User
from django.test import RequestFactory, TestCase
from django.urls import reverse
from rest_framework.authentication import SessionAuthentication
from rest_framework.request import Request
from rest_framework.test import APIClient

from access import shadow
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON, SHADOW, Actor
from rest_framework.exceptions import PermissionDenied

from gamedays.api.game_views import GameScoreAPIView
from gamedays.api.write_guards import authorize_game_write, device_lock_response
from gamedays.models import GameOfficial, Gameinfo, GameSetup
from core.authz.drf import CanPermission
from gamedays.permissions import (
    GamedayOwnerOrStaff,
    IsAuthenticatedOrGamedayOwnerOrStaff,
    authz_actor,
    user_actor,
)


from gamedays.season_rollover_views import SeasonCreateView
from gamedays.service.team_permission import PermissionHelper
from core.authz.adapters import check
from core.authz.views import actor_for
from gamedays.views import GamedayCreateView, GamedayUpdateView


def gameday_edit():
    """The gameday write choke point since R3-2."""
    return CanPermission("gameday.edit", per_object=True, legacy=GamedayOwnerOrStaff)


def staff_gameday_test(view) -> bool:
    """What the staff pages' ``CanRequiredMixin`` decides (R3-2)."""
    actor, league = actor_for(view.request)
    return check(
        actor, view.can_action, view.get_can_object(), league, view.legacy_check
    )


def drf_request(user, method="put"):
    """A DRF request authenticated as a view's ``initial()`` would do it."""
    http = getattr(RequestFactory(), method)("/")
    http.user = user
    http._dont_enforce_csrf_checks = True
    request = Request(http, authenticators=[SessionAuthentication()])
    request.user  # authenticate now
    return request


def django_request(user, method="get"):
    request = getattr(RequestFactory(), method)("/")
    request.user = user
    return request


class ChokeBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.staff = User.objects.create_user("staff", is_staff=True)
        cls.plain = User.objects.create_user("plain")
        cls.sa = cls.w.user_with("sa", preset="SYSTEM_ADMIN").user

    def setUp(self):
        shadow.flush()

    def shadow_all(self):
        set_rollout(league="all", area="all", mode=SHADOW)

    def disagreement(self, call):
        with self.assertLogs("authz.shadow", "WARNING") as logs:
            result = call()
        return result, logs.output[0]


class TestAuthzActor(ChokeBase):
    def test_a_django_request_gets_the_view_adapters_actor_once(self):
        request = django_request(self.plain)
        with self.assertNumQueries(0):
            actor = authz_actor(request)
            assert authz_actor(request) is actor
        assert actor.user == self.plain

    def test_an_authenticated_drf_request_gets_its_actor_once(self):
        request = drf_request(self.plain)
        with self.assertNumQueries(0):
            actor = authz_actor(request)
            assert authz_actor(request) is actor
        assert actor.user_id == self.plain.pk

    def test_a_bound_drf_actor_is_reused(self):
        request = drf_request(self.plain)
        bound = Actor(user=self.plain)
        request._authz_drf_bound = (bound, None)
        with self.assertNumQueries(0):
            assert authz_actor(request) is bound

    def test_an_unauthenticated_drf_request_is_not_authenticated_again(self):
        http = RequestFactory().put("/")
        request = Request(http)
        request.user = self.plain  # a direct call, as in characterization tests
        with self.assertNumQueries(0):
            actor = authz_actor(request)
        assert actor.user == self.plain
        assert request.user == self.plain  # DRF did not reset it to anonymous

    def test_user_actor_is_kept_on_the_user(self):
        user = User.objects.get(pk=self.plain.pk)
        with self.assertNumQueries(0):
            assert user_actor(user) is user_actor(user)


class TestGamedayPermissions(ChokeBase):
    def test_off_answers_with_the_legacy_rule_for_one_query(self):
        perm = gameday_edit()
        with self.assertNumQueries(1):  # the rollout rows
            assert perm.has_object_permission(drf_request(self.staff), None, self.w.gd)
        with self.assertNumQueries(1):  # the author is loaded with the gameday
            assert not perm.has_object_permission(
                drf_request(self.plain), None, self.w.gd
            )

    def test_shadow_logs_a_widening_and_keeps_the_legacy_refusal(self):
        self.shadow_all()
        perm = gameday_edit()
        request = drf_request(self.sa)
        with self.assertNumQueries(2):  # rows, grants
            allowed, line = self.disagreement(
                lambda: perm.has_object_permission(request, None, self.w.gd)
            )
        assert allowed is False
        assert "kind=widening" in line and "action=gameday.edit" in line

    def test_a_game_object_is_judged_on_its_gameday(self):
        self.shadow_all()
        perm = IsAuthenticatedOrGamedayOwnerOrStaff()
        request = drf_request(self.staff)
        with self.assertNumQueries(2):  # rows, grants
            allowed, line = self.disagreement(
                lambda: perm.has_object_permission(request, None, self.w.g1)
            )
        assert allowed is True
        assert "kind=narrowing" in line and f"obj=Gameday:{self.w.gd.pk}" in line


class TestGamedayChildPermission(ChokeBase):
    def test_reads_are_open_and_an_object_without_a_gameday_is_refused(self):
        perm = IsAuthenticatedOrGamedayOwnerOrStaff()
        with self.assertNumQueries(0):
            assert perm.has_object_permission(
                drf_request(self.plain, "get"), None, object()
            )
            assert not perm.has_object_permission(
                drf_request(self.staff), None, SimpleNamespace(gameinfo=None)
            )

    def test_a_crew_row_is_judged_through_its_game(self):
        perm = IsAuthenticatedOrGamedayOwnerOrStaff()
        row = SimpleNamespace(gameinfo=self.w.g1)
        with self.assertNumQueries(1):  # the rollout rows
            assert perm.has_object_permission(drf_request(self.staff), None, row)


def game_write_refused(request, game):
    """The view's ``game.score`` object check (R3-4): the refusal, or None."""
    try:
        request.parser_context = {"view": GameScoreAPIView()}
        authorize_game_write(request, game)
    except PermissionDenied as refused:
        return refused
    return None


class TestGameWritePath(ChokeBase):
    def test_off_never_loads_the_game(self):
        with self.assertNumQueries(1):  # the rollout rows; the lazy game stays unread
            assert game_write_refused(drf_request(self.plain), self.w.g1.pk) is None

    def test_shadow_compares_game_score_and_allows(self):
        self.shadow_all()
        request = drf_request(self.plain)
        with self.assertNumQueries(3):  # rows, the game with its gameday, grants
            refused, line = self.disagreement(
                lambda: game_write_refused(request, self.w.g1.pk)
            )
        assert refused is None
        assert "kind=narrowing" in line and "action=game.score" in line
        assert f"obj=Gameinfo:{self.w.g1.pk}" in line

    def test_a_loaded_game_costs_shadow_the_grants_only(self):
        self.shadow_all()
        game = Gameinfo.objects.select_related("gameday").get(pk=self.w.g1.pk)
        request = drf_request(self.plain)
        with self.assertNumQueries(2):  # rows, grants
            refused, _ = self.disagreement(lambda: game_write_refused(request, game))
        assert refused is None

    def test_on_refuses_without_the_right_and_allows_with_it(self):
        set_rollout(league="all", area="scoring", mode=ON)
        with self.assertNumQueries(3):
            refused = game_write_refused(drf_request(self.plain), self.w.g1.pk)
        assert refused.status_code == HTTPStatus.FORBIDDEN
        assert refused.detail == "Du hast keine Berechtigung für diese Aktion."
        with self.assertNumQueries(2):  # a loaded game is used as it is
            assert game_write_refused(drf_request(self.sa), self.w.g1) is None

    def test_the_device_lock_answers_the_refusal_first(self):
        set_rollout(league="all", area="scoring", mode=ON)
        with self.assertNumQueries(3):
            with self.assertRaises(PermissionDenied):
                request = drf_request(self.plain)
                request.parser_context = {"view": GameScoreAPIView()}
                device_lock_response(request, self.w.g1.pk)

    # query-assertion-exempt: a full request whose middleware reads differ by database; the refusal's budget is asserted in test_on_refuses_without_the_right_and_allows_with_it
    def test_a_setup_write_is_refused_in_on(self):
        set_rollout(league="all", area="scoring", mode=ON)
        client = APIClient()
        client.force_authenticate(self.plain)
        url = reverse("api-game-setup", kwargs={"pk": self.w.g1.pk})
        response = client.put(url, {"homeCaptain": "a"}, format="json")
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert not GameSetup.objects.filter(gameinfo=self.w.g1).exists()


class TestGameOfficialsWrite(ChokeBase):
    # query-assertion-exempt: a full request whose middleware reads differ by database; the hook's budget is asserted in TestGameWritePath
    def test_an_officials_write_is_refused_in_on(self):
        set_rollout(league="all", area="scoring", mode=ON)
        client = APIClient()
        client.force_authenticate(self.plain)
        url = reverse("api-game-officials", kwargs={"pk": self.w.g1.pk})
        payload = [{"name": "x", "position": "Referee"}]
        response = client.put(url, payload, format="json")
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert not GameOfficial.objects.filter(gameinfo=self.w.g1).exists()


class TestStaffPages(ChokeBase):
    def view(self, cls, user, **kwargs):
        view = cls()
        view.setup(django_request(user), **kwargs)
        return view

    def test_off_reads_neither_the_gameday_nor_the_grants(self):
        view = self.view(GamedayUpdateView, self.staff, pk=self.w.gd.pk)
        with self.assertNumQueries(1):
            assert staff_gameday_test(view) is True

    def test_shadow_compares_gameday_edit_on_the_urls_gameday(self):
        self.shadow_all()
        view = self.view(GamedayUpdateView, self.staff, pk=self.w.gd.pk)
        with self.assertNumQueries(3):  # rows, the gameday, grants
            allowed, line = self.disagreement(lambda: staff_gameday_test(view))
        assert allowed is True
        assert "action=gameday.edit" in line and f"obj=Gameday:{self.w.gd.pk}" in line

    def test_create_has_no_gameday_and_no_league_switch(self):
        self.shadow_all()
        view = self.view(GamedayCreateView, self.plain)
        with self.assertNumQueries(1):
            with self.assertNoLogs("authz.shadow", "WARNING"):
                assert staff_gameday_test(view) is False

    def test_a_missing_gameday_falls_back_to_legacy(self):
        self.shadow_all()
        view = self.view(GamedayUpdateView, self.staff, pk=999999)
        with self.assertNumQueries(2):  # rows, the missing gameday
            assert staff_gameday_test(view) is True

    def test_season_pages_compare_platform_configure(self):
        self.shadow_all()
        view = self.view(SeasonCreateView, self.staff)
        with self.assertNumQueries(2):  # rows, grants
            allowed, line = self.disagreement(lambda: staff_gameday_test(view))
        assert allowed is True
        assert "league=sys area=admin action=platform.configure" in line


class TestTeamPermission(ChokeBase):
    def test_off_adds_exactly_the_rollout_query(self):
        account = User.objects.create_user(self.w.x.name)
        # query-budget: the legacy team lookup, plus 1 for the rollout rows
        with self.assertNumQueries(2):
            assert PermissionHelper.has_staff_or_user_permission(
                django_request(account), self.w.x.pk
            )
        with self.assertNumQueries(1):  # staff never read the team in off
            assert PermissionHelper.has_staff_or_user_permission(
                django_request(self.staff), self.w.x.pk
            )

    def test_a_missing_team_is_refused_as_before(self):
        with self.assertNumQueries(2):
            assert not PermissionHelper.has_staff_or_user_permission(
                django_request(self.plain), 999999
            )

    def test_shadow_compares_roster_read_on_the_team(self):
        self.shadow_all()
        account = User.objects.create_user(self.w.x.name)
        request = django_request(account)
        with self.assertNumQueries(4):  # rows, team, its current leagues, grants
            allowed, line = self.disagreement(
                lambda: PermissionHelper.has_staff_or_user_permission(
                    request, self.w.x.pk
                )
            )
        assert allowed is True
        assert "kind=narrowing" in line and "action=roster.read" in line
        assert f"obj=Team:{self.w.x.pk}" in line
        assert self.w.x.name not in line.split("obj=")[0]  # ids only

    def test_anonymous_without_a_team_stays_refused(self):
        with self.assertNumQueries(2):
            assert not PermissionHelper.has_staff_or_user_permission(
                django_request(AnonymousUser()), None
            )
