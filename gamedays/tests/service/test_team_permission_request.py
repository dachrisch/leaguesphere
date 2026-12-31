"""PermissionHelper.get_user_request_permission with real teams."""

from types import SimpleNamespace

from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase, override_settings

from access.models import SYSTEM, Grant
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON
from gamedays.service.team_permission import PermissionHelper
from gamedays.tests.setup_factories.factories import TeamFactory


def _request(username, is_staff):
    return SimpleNamespace(user=SimpleNamespace(username=username, is_staff=is_staff))


class TestUserRequestPermission(TestCase):
    """One team lookup and one rollout lookup per call, however many teams exist."""

    def setUp(self):
        TeamFactory(name="Bystanders")

    def test_staff_is_flagged_and_matched_against_the_team(self):
        team = TeamFactory(name="Staffers")
        # team lookup + the rollout rows the roster.read area lookup reads
        with self.assertNumQueries(2):
            permission = PermissionHelper.get_user_request_permission(
                _request("Staffers", True), team.pk
            )
        assert permission.is_staff is True
        assert permission.is_user is True

    def test_non_staff_team_account(self):
        team = TeamFactory(name="Owners")
        # team lookup + the rollout rows the roster.read area lookup reads
        with self.assertNumQueries(2):
            permission = PermissionHelper.get_user_request_permission(
                _request("Owners", False), team.pk
            )
        assert permission.is_staff is False
        assert permission.is_user is True
        assert permission.is_user_or_staff() is True

    def test_unknown_team_grants_nothing(self):
        with self.assertNumQueries(1):
            permission = PermissionHelper.get_user_request_permission(
                _request("nobody", False), 999999
            )
        assert permission.is_user_or_staff() is False


@override_settings(AUTHZ_CONTEXT=True)
class TestUserRequestPermissionRbac(TestCase):
    """With the rosters area on, the kernel decides the unmasked read (F1)."""

    @classmethod
    def setUpTestData(cls):
        cls.world = World()
        cls.team = cls.world.x
        cls.reader = User.objects.create_user("reader")
        Grant.objects.grant(cls.reader, by=SYSTEM, action="roster.read", team=cls.team)
        cls.editor = User.objects.create_user("editor")
        Grant.objects.grant(cls.editor, by=SYSTEM, action="roster.edit", team=cls.team)
        cls.la = cls.world.user_with(
            "la", preset="LEAGUE_ADMIN", league=cls.world.a
        ).user
        cls.staff = User.objects.create_user("staffer", is_staff=True)
        cls.account = User.objects.create_user(cls.team.name)
        cls.nobody = User.objects.create_user("nobody")

    def setUp(self):
        set_rollout(league="all", area="rosters", mode=ON)

    def _request(self, user):
        request = RequestFactory().get("/")
        request.user = user
        return request

    def _permission(self, user):
        return PermissionHelper.get_user_request_permission(
            self._request(user), self.team.pk
        )

    # query-assertion-exempt: RBAC outcome; the page budget is pinned in teammanager test_team_dashboard
    def test_a_roster_read_grant_is_unmasked(self):
        assert self._permission(self.reader).is_user_or_staff() is True

    # query-assertion-exempt: RBAC outcome; the page budget is pinned in teammanager test_team_dashboard
    def test_a_league_admin_is_unmasked(self):
        assert self._permission(self.la).is_user_or_staff() is True

    # query-assertion-exempt: RBAC outcome; the page budget is pinned in teammanager test_team_dashboard
    def test_a_roster_edit_only_grant_is_not_a_read(self):
        assert self._permission(self.editor).is_user_or_staff() is False

    # query-assertion-exempt: RBAC outcome; the page budget is pinned in teammanager test_team_dashboard
    def test_staff_without_a_grant_is_not_unmasked(self):
        permission = self._permission(self.staff)
        assert permission.is_user_or_staff() is False
        assert permission.is_staff is False

    # query-assertion-exempt: RBAC outcome; the page budget is pinned in teammanager test_team_dashboard
    def test_a_team_name_account_without_a_grant_is_not_unmasked(self):
        assert self._permission(self.account).is_user_or_staff() is False

    # query-assertion-exempt: RBAC outcome; the page budget is pinned in teammanager test_team_dashboard
    def test_nobody_is_not_unmasked(self):
        assert self._permission(self.nobody).is_user_or_staff() is False

    # query-assertion-exempt: RBAC outcome; the page budget is pinned in teammanager test_team_dashboard
    def test_the_legacy_rules_stay_while_the_area_is_off(self):
        set_rollout(league="all", area="rosters", mode="off")
        assert self._permission(self.staff).is_user_or_staff() is True
        assert self._permission(self.account).is_user_or_staff() is True
        assert self._permission(self.nobody).is_user_or_staff() is False
