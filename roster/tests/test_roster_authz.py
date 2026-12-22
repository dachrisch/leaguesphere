"""Authorization scaffolding (plan Phase 1): every helper returns the legacy
result while the RBAC rollout is OFF and no policy is registered."""

from types import SimpleNamespace

from django.test import RequestFactory, TestCase

from core.authz import port, unregister_policy
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    GameinfoFactory,
    GamedayFactory,
    GameresultFactory,
    TeamFactory,
)
from roster.service.roster_authz import (
    roster_edit_allowed,
    roster_read_allowed,
    roster_team_edit_allowed,
    transfer_accept_allowed,
    transfer_league_allowed,
    transfer_release_allowed,
)


class TestRosterAuthzOff(TestCase):
    def setUp(self):
        saved = (port._can, port._scopes_for, port._rollout)
        self.addCleanup(lambda: setattr(port, "_can", saved[0]))
        self.addCleanup(lambda: setattr(port, "_scopes_for", saved[1]))
        self.addCleanup(lambda: setattr(port, "_rollout", saved[2]))
        unregister_policy()

    def _request(self, user):
        request = RequestFactory().get("/")
        request.user = user
        return request

    def test_roster_read_and_edit_return_legacy_permission(self):
        staff = DBSetup().create_new_user("authz-staff", is_staff=True)
        team = TeamFactory(name="Authz Team")
        playerlist = SimpleNamespace(team_id=team.pk)

        with self.assertNumQueries(0):
            assert roster_read_allowed(self._request(staff), playerlist) is True
        with self.assertNumQueries(0):
            assert roster_edit_allowed(self._request(staff), playerlist) is True

        team_user = DBSetup().create_new_user(team.name, is_staff=False)
        with self.assertNumQueries(1):
            assert roster_read_allowed(self._request(team_user), playerlist) is True
        with self.assertNumQueries(1):
            assert roster_edit_allowed(self._request(team_user), playerlist) is True

        outsider = DBSetup().create_new_user("authz-outsider", is_staff=False)
        with self.assertNumQueries(2):
            assert roster_read_allowed(self._request(outsider), playerlist) is False
        with self.assertNumQueries(2):
            assert roster_edit_allowed(self._request(outsider), playerlist) is False

    def test_roster_team_edit_returns_legacy_permission(self):
        staff = DBSetup().create_new_user("authz-team-staff", is_staff=True)
        team = TeamFactory(name="Authz Team Scope")

        with self.assertNumQueries(0):
            assert roster_team_edit_allowed(self._request(staff), team) is True

        team_user = DBSetup().create_new_user(team.name, is_staff=False)
        with self.assertNumQueries(1):
            assert roster_team_edit_allowed(self._request(team_user), team) is True

        outsider = DBSetup().create_new_user("authz-team-outsider", is_staff=False)
        with self.assertNumQueries(2):
            assert roster_team_edit_allowed(self._request(outsider), team) is False

    def test_transfer_release_returns_legacy_sending_team_check(self):
        team = TeamFactory(name="Authz Transfer Team")
        playerlist = SimpleNamespace(team_id=team.pk)
        team_user = DBSetup().create_new_user(team.name, is_staff=False)
        outsider = DBSetup().create_new_user("authz-transfer-outsider", is_staff=False)

        with self.assertNumQueries(1):
            assert (
                transfer_release_allowed(self._request(team_user), playerlist) is True
            )
        with self.assertNumQueries(2):
            assert (
                transfer_release_allowed(self._request(outsider), playerlist) is False
            )

    def test_transfer_accept_belongs_to_the_receiving_team(self):
        # D26 (amended 2026-12-16): the receiving team's manager may still
        # reject (and this right also unmasks the inbox for them); the Liga
        # decides completion, and stays with staff while the RBAC area is off.
        staff = DBSetup().create_new_user("authz-transfer-staff", is_staff=True)
        team = TeamFactory(name="Authz Accept Team")

        with self.assertNumQueries(0):
            assert transfer_accept_allowed(self._request(staff), team) is True
        with self.assertNumQueries(0):
            assert transfer_league_allowed(self._request(staff), team) is True

        team_user = DBSetup().create_new_user(team.name, is_staff=False)
        with self.assertNumQueries(1):
            assert transfer_accept_allowed(self._request(team_user), team) is True

        non_staff = DBSetup().create_new_user("authz-accept-team", is_staff=False)
        with self.assertNumQueries(2):
            assert transfer_accept_allowed(self._request(non_staff), team) is False
        with self.assertNumQueries(0):
            assert transfer_league_allowed(self._request(non_staff), team) is False
