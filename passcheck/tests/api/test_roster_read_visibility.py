"""R5-2 closes R0-5's known GET gap under the ``visibility`` area.

R0-5 left the roster GET open to any login and R3-5 gated it under ``rosters``.
R5-2 adds the ``visibility`` gate: *on* the object-bound kernel rule decides
(the officiating team's TM/SCOREKEEPER D35, the acting signed-up referee D30,
the league's LA), *shadow* keeps today and records the comparison, *off* is
today exactly (any login, unmasked) — the zero-diff state.

World (``access.tests.world``): on gd (league A) g1 is officiated by X
(Y vs Z); gd_b (league B) has g_b officiated by Z (X vs Y).
"""

import datetime

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from access import shadow
from access.service.rollout import set_rollout
from access.tests.world import World
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.constants import MOODLE_LOGGED_IN_USER
from passcheck.api.urls import API_PASSCHECK_SERVICE_PLAYERS
from passcheck.models import EligibilityRule
from passcheck.tests.setup_factories.factories_passcheck import PlayerlistFactory

WORLD_DATE = datetime.date(2030, 5, 4)
ROSTER = "response.data"


@override_settings(DEBUG=True, DEBUG_DATE=WORLD_DATE)
class _Case(TestCase):
    def setUp(self):
        pin_request_path_caches()
        shadow.flush()

    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        w = cls.w
        cls.tm_x = w.user_with("tm-x", preset="TEAM_MANAGER", team=w.x).user
        cls.tm_y = w.user_with("tm-y", preset="TEAM_MANAGER", team=w.y).user
        cls.sk_x = w.user_with("sk-x", preset="SCOREKEEPER", team=w.x).user
        cls.la_a = w.user_with("la-a", preset="LEAGUE_ADMIN", league=w.a).user
        cls.la_b = w.user_with("la-b", preset="LEAGUE_ADMIN", league=w.b).user
        cls.nobody = User.objects.create_user("nobody")
        rule = EligibilityRule.objects.create(
            league=w.a, max_gamedays=99, minimum_player_strength=0
        )
        rule.eligible_in.add(w.a)
        cls.player = PlayerlistFactory(
            team=w.y,
            player__person__first_name="Fia",
            player__person__last_name="Female",
        )

    def url(self, team, gameday):
        return reverse(
            API_PASSCHECK_SERVICE_PLAYERS,
            kwargs={"pk": team.pk, "gameday": gameday.pk},
        )

    def get(self, user, team, gameday, queries=None):
        client = APIClient()
        client.force_authenticate(user)
        pin_request_path_caches()
        call = client.get(self.url(team, gameday))
        if queries is not None:
            with self.assertNumQueries(queries):
                call = client.get(self.url(team, gameday))
        return call

    def as_referee(self):
        """A Moodle-only referee: a session with an acting official, no user."""
        client = Client(enforce_csrf_checks=True)
        session = client.session
        session[MOODLE_LOGGED_IN_USER] = self.w.official.pk
        session.save()
        client.cookies["csrftoken"] = "a" * 32
        return client

    @staticmethod
    def names(response):
        return [
            (row["first_name"], row["last_name"])
            for row in response.data["team"]["roster"]
        ]


class TestVisibilityOn(_Case):
    """The visibility area alone closes the gap, even with rosters off."""

    def setUp(self):
        super().setUp()
        set_rollout(league="all", area="visibility", mode="on")

    # query-assertion-exempt: full requests through the middleware; the count is pinned in test_the_read_still_costs_todays_queries
    def test_a_login_without_a_grant_is_refused(self):
        assert self.get(self.nobody, self.w.y, self.w.gd).status_code == 403

    # query-assertion-exempt: full requests through the middleware; the count is pinned in test_the_read_still_costs_todays_queries
    def test_the_officiating_team_manager_reads_the_opponents_roster(self):
        response = self.get(self.tm_x, self.w.y, self.w.gd)
        assert response.status_code == 200
        assert self.names(response) == [("Fia", "Female")]

    # query-assertion-exempt: full requests through the middleware; the count is pinned in test_the_read_still_costs_todays_queries
    def test_the_officiating_scorekeeper_reads_it(self):
        assert self.get(self.sk_x, self.w.y, self.w.gd).status_code == 200

    # query-assertion-exempt: full requests through the middleware; the count is pinned in test_the_read_still_costs_todays_queries
    def test_the_teams_own_manager_reads_its_roster(self):
        assert self.get(self.tm_y, self.w.y, self.w.gd).status_code == 200

    # query-assertion-exempt: full requests through the middleware; the count is pinned in test_the_read_still_costs_todays_queries
    def test_the_league_admin_reads_its_league_but_not_another(self):
        assert self.get(self.la_a, self.w.y, self.w.gd).status_code == 200
        assert self.get(self.la_b, self.w.y, self.w.gd).status_code == 403

    def test_a_signed_up_referee_reads_a_playing_team(self):
        self.w.signup(self.w.gd)
        assert self.as_referee().get(self.url(self.w.y, self.w.gd)).status_code == 200

    def test_a_referee_not_signed_up_is_refused(self):
        assert self.as_referee().get(self.url(self.w.y, self.w.gd)).status_code == 403

    def test_anonymous_is_refused(self):
        response = APIClient().get(self.url(self.w.y, self.w.gd))
        assert response.status_code == 401


class TestVisibilityOff(_Case):
    """Today exactly (R0-5): any login reads, unmasked."""

    def setUp(self):
        super().setUp()
        set_rollout(league="all", area="visibility", mode="off")

    def test_any_login_still_reads_unmasked(self):
        response = self.get(self.nobody, self.w.y, self.w.gd)
        assert response.status_code == 200
        assert self.names(response) == [("Fia", "Female")]

    def test_anonymous_is_still_refused(self):
        response = APIClient().get(self.url(self.w.y, self.w.gd))
        assert response.status_code == 401

    def test_the_read_still_costs_todays_queries(self):
        client = APIClient()
        client.force_authenticate(self.nobody)
        url = self.url(self.w.y, self.w.gd)
        # warm the process-wide and per-user caches exactly as production does
        pin_request_path_caches()
        client.get(url)
        pin_request_path_caches()
        with self.assertNumQueries(10):
            response = client.get(url)
        assert response.status_code == 200


class TestVisibilityShadow(_Case):
    """Shadow keeps today's answer and records the comparison (R5-2)."""

    def setUp(self):
        super().setUp()
        set_rollout(league="all", area="visibility", mode="shadow")

    # query-assertion-exempt: a shadow decision's count is not a response budget
    def test_a_stranger_is_still_read_and_the_narrowing_is_logged(self):
        with self.assertLogs("authz.shadow", "WARNING") as logs:
            response = self.get(self.nobody, self.w.y, self.w.gd)
        assert response.status_code == 200
        line = logs.output[0]
        assert "area=visibility" in line
        assert "kind=narrowing" in line
        assert "legacy=True new=False" in line

    # query-assertion-exempt: a shadow decision's count is not a response budget
    def test_the_officiating_manager_agrees(self):
        with self.assertNoLogs("authz.shadow", "WARNING"):
            response = self.get(self.tm_x, self.w.y, self.w.gd)
        assert response.status_code == 200
