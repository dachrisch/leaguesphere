"""R3-5 on top of R3-2 and R3-4: the Moodle-only referee, the write audit
(D5) and the active league.

Full requests run every middleware, whose reads differ by database; the
decision budgets are asserted in ``test_passcheck_kernel.py``.
"""

import datetime
from http import HTTPStatus
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from access.models import AuditEvent
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import OFF, ON
from core.authz.sources import HEADER, SESSION_KEY
from gamedays.models import SeasonLeagueTeam, Team
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.constants import MOODLE_LOGGED_IN_USER
from passcheck.api.urls import API_PASSCHECK_SERVICE, API_PASSCHECK_SERVICE_PLAYERS
from passcheck.models import PasscheckVerification

CSRF = "a" * 32
BODY = {"roster": [], "official_name": "Ref", "note": ""}


@override_settings(DEBUG=True, DEBUG_DATE=datetime.date(2030, 5, 4))
class _Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        w = cls.w
        cls.tm_x = w.user_with("tm-x", preset="TEAM_MANAGER", team=w.x).user
        cls.la_a = w.user_with("la-a", preset="LEAGUE_ADMIN", league=w.a).user
        cls.sa = w.user_with("sa", preset="SYSTEM_ADMIN").user

    def setUp(self):
        pin_request_path_caches()

    def roster_url(self, team, gameday):
        return reverse(
            API_PASSCHECK_SERVICE_PLAYERS,
            kwargs={"pk": team.pk, "gameday": gameday.pk},
        )

    def as_referee(self):
        """A Moodle-only referee: a session with an acting official, no user."""
        client = Client(enforce_csrf_checks=True)
        session = client.session
        session[MOODLE_LOGGED_IN_USER] = self.w.official.pk
        session.save()
        client.cookies["csrftoken"] = CSRF
        return client

    def put(self, client, team, gameday):
        return client.put(
            self.roster_url(team, gameday),
            BODY,
            content_type="application/json",
            HTTP_X_CSRFTOKEN=CSRF,
        )


class TestMoodleReferee(_Base):
    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_signed_up_referee_lists_and_submits_with_the_area_on(self):
        set_rollout(league="all", area="rosters", mode=ON)
        self.w.signup(self.w.gd)
        client = self.as_referee()
        games = client.get(reverse(API_PASSCHECK_SERVICE))
        assert games.status_code == HTTPStatus.OK
        assert sorted(g["id"] for g in games.data["games"]) == sorted(
            [self.w.g1.pk, self.w.g2.pk]
        )
        assert self.put(client, self.w.y, self.w.gd).status_code == HTTPStatus.OK
        row = PasscheckVerification.objects.get(team=self.w.y, gameday=self.w.gd)
        assert row.user_id is None and row.official_id == self.w.official.pk

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_a_referee_not_signed_up_is_refused_with_a_403(self):
        set_rollout(league="all", area="rosters", mode=ON)
        response = self.put(self.as_referee(), self.w.y, self.w.gd)
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert not PasscheckVerification.objects.exists()

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_with_the_area_off_the_referee_gets_todays_401(self):
        set_rollout(league="all", area="rosters", mode=OFF)
        self.w.signup(self.w.gd)
        client = self.as_referee()
        assert client.get(reverse(API_PASSCHECK_SERVICE)).status_code == 401
        assert self.put(client, self.w.y, self.w.gd).status_code == 401
        assert not PasscheckVerification.objects.exists()


class TestWriteAudit(_Base):
    """D5: a SYSTEM_ADMIN's roster write is audited where the area is on."""

    def put_as(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client.put(self.roster_url(self.w.y, self.w.gd), BODY, format="json")

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_a_system_admin_write_records_an_audit_event(self):
        set_rollout(league="all", area="rosters", mode=ON)
        assert self.put_as(self.sa).status_code == HTTPStatus.OK
        row = AuditEvent.objects.get()
        assert (row.actor_id, row.action, row.scope_key) == (
            self.sa.pk,
            "passcheck.run",
            f"league:{self.w.a.pk}",
        )
        assert row.object_ref.startswith("Gameinfo:")

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_a_league_admin_write_records_none(self):
        set_rollout(league="all", area="rosters", mode=ON)
        assert self.put_as(self.la_a).status_code == HTTPStatus.OK
        assert not AuditEvent.objects.exists()

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_with_the_area_off_nothing_is_audited(self):
        staff = User.objects.create_user("staff", is_staff=True)
        assert self.put_as(staff).status_code == HTTPStatus.OK
        assert not AuditEvent.objects.exists()


class TestActiveLeague(_Base):
    """The mode follows the game's league, not the active league (R3-2).

    ``rosters`` is on in league A only. The personal TM of X has no team
    account, so today's rule refuses them: a 200 means the kernel decided.
    """

    def setUp(self):
        super().setUp()
        set_rollout(league=self.w.a, area="rosters", mode=ON)

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_a_session_league_switch_does_not_change_the_decision(self):
        client = Client()
        client.force_login(self.tm_x)
        session = client.session
        session[SESSION_KEY] = self.w.b.pk
        session.save()
        response = client.put(
            self.roster_url(self.w.y, self.w.gd), BODY, content_type="application/json"
        )
        assert response.status_code == HTTPStatus.OK

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_a_token_league_header_does_not_change_the_decision(self):
        from knox.models import AuthToken

        client = APIClient()
        token = AuthToken.objects.create(self.tm_x)[1]
        client.credentials(
            HTTP_AUTHORIZATION=f"Token {token}", **{HEADER: self.w.b.slug}
        )
        allowed = client.put(self.roster_url(self.w.y, self.w.gd), BODY, format="json")
        assert allowed.status_code == HTTPStatus.OK
        # and the switch does not open B's game to X either (X does not officiate it)
        refused = client.put(
            self.roster_url(self.w.x, self.w.gd_b), BODY, format="json"
        )
        assert refused.status_code == HTTPStatus.FORBIDDEN


class TestNoGameFallback(_Base):
    """A team without a game on the gameday is decided on the team (D32):
    its own league's admin may, another league's admin and a referee signed
    up for that day may not (security review of #2932)."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        w = cls.w
        cls.la_b = w.user_with("la-b", preset="LEAGUE_ADMIN", league=w.b).user
        # Q plays in league A this season but has no game on gd
        cls.q = Team.objects.create(name="Q", description="Q", location="x")
        SeasonLeagueTeam.objects.get(season=w.season, league=w.a).teams.add(cls.q)

    def setUp(self):
        super().setUp()
        set_rollout(league="all", area="rosters", mode=ON)
        patcher = patch(
            "passcheck.service.passcheck_service.PasscheckService"
            ".get_roster_with_validation",
            return_value={"team": {}},
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def as_user(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_another_leagues_admin_is_refused_on_read_and_write(self):
        client = self.as_user(self.la_b)
        url = self.roster_url(self.q, self.w.gd)
        assert client.get(url).status_code == HTTPStatus.FORBIDDEN
        assert client.put(url, BODY, format="json").status_code == 403
        assert not PasscheckVerification.objects.exists()

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_the_teams_own_league_admin_is_allowed(self):
        client = self.as_user(self.la_a)
        url = self.roster_url(self.q, self.w.gd)
        assert client.get(url).status_code == HTTPStatus.OK
        assert client.put(url, BODY, format="json").status_code == HTTPStatus.OK

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_a_signed_up_referee_reads_a_playing_team_but_not_a_team_without_a_game(
        self,
    ):
        self.w.signup(self.w.gd)
        client = self.as_referee()
        playing = client.get(self.roster_url(self.w.y, self.w.gd))
        assert playing.status_code == HTTPStatus.OK
        idle = client.get(self.roster_url(self.q, self.w.gd))
        assert idle.status_code == HTTPStatus.FORBIDDEN
        assert self.put(client, self.q, self.w.gd).status_code == 403


class TestVerificationName(TestCase):
    def test_an_official_only_verification_names_the_official(self):
        w = World()
        row = PasscheckVerification.objects.create(
            team=w.y, gameday=w.gd, user=None, official=w.official, official_name="R"
        )
        row = PasscheckVerification.objects.get(pk=row.pk)
        # the official, the gameday, the team, the official's team
        with self.assertNumQueries(4):
            text = str(row)
        assert "None" not in text and "Ef, R" in text
        by_user = PasscheckVerification(
            team=w.y, gameday=w.gd, user=w.author, official_name="R"
        )
        with self.assertNumQueries(0):
            assert str(by_user).endswith("(author)")
