"""Passcheck keeps its own permission: ``passcheck.run`` (plan rev3 §2 #18).

The roster and transfer helpers moved to ``roster.service.roster_authz`` in
Phase R2; this is the one gate verification still owns, and its legacy thunk is
``PasscheckRosterAPIView._may_write_roster``.
"""

from django.test import RequestFactory, TestCase

from core.authz import port, unregister_policy
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameresultFactory,
    GameinfoFactory,
    TeamFactory,
)
from passcheck.service.roster_authz import passcheck_run_allowed


class TestPasscheckRunAuthzOff(TestCase):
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

    def test_passcheck_run_returns_legacy_may_write_roster(self):
        author = DBSetup().create_new_user("authz-author", is_staff=False)
        staff = DBSetup().create_new_user("authz-run-staff", is_staff=True)
        home = TeamFactory(name="AuthzHomeTeam")
        officials = TeamFactory(name="AuthzOfficialsTeam")
        gameday = GamedayFactory(author=author)
        game = GameinfoFactory(gameday=gameday, officials=officials)
        GameresultFactory(gameinfo=game, team=home, isHome=True)

        home_user = DBSetup().create_new_user(home.name, is_staff=False)
        officials_user = DBSetup().create_new_user(officials.name, is_staff=False)
        outsider = DBSetup().create_new_user("authz-run-outsider", is_staff=False)

        with self.assertNumQueries(0):
            assert passcheck_run_allowed(self._request(staff), gameday) is True
        with self.assertNumQueries(0):
            assert passcheck_run_allowed(self._request(author), gameday) is True
        with self.assertNumQueries(1):
            assert passcheck_run_allowed(self._request(home_user), gameday) is True
        with self.assertNumQueries(1):
            assert passcheck_run_allowed(self._request(officials_user), gameday) is True
        with self.assertNumQueries(1):
            assert passcheck_run_allowed(self._request(outsider), gameday) is False
