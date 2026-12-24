"""``game.score`` at the field (RBAC R3-4, D18, D30, D46).

Who may write a game: the officiating team's managers and scorekeepers, the
teams playing that gameday (D46), referees signed up for the gameday (D30) and
the league admin; a finished game only the league admin. *Off* (every league
today) answers as before: any signed-in user writes. A Moodle-only referee is
an actor of its own (an official, no user); their rows store ``official``
instead of ``author``.

Full requests run through the middleware, whose reads differ by database
(the session, the db guard), so their query budget is asserted where the
decision is made (``TestDecisionBudget``) and the request tests are exempt.
"""

from http import HTTPStatus

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from rest_framework.test import APIClient

from access import shadow
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import OFF, ON, SHADOW, register_shadow
from core.authz.sources import HEADER, SESSION_KEY
from gameevents.models import GameEvent
from gameevents.service.reconcile import rebuild_game
from gamedays.api.game_views import GameScoreAPIView
from gamedays.api.write_guards import authorize_game_write
from gamedays.models import GameOfficial, Gameinfo, GameSetup, TeamLog
from gamedays.service.gameday_form_service import GamedayFormService
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.constants import MOODLE_LOGGED_IN_USER

CSRF = "a" * 32
REFUSED = "Du hast keine Berechtigung für diese Aktion."


def envelope(side="home", code="touchdown", client_id="c-1"):
    return {
        "client_id": client_id,
        "events": [
            {"type": "score", "code": code, "side": side, "player": 7, "period": 1}
        ],
    }


class ScoreBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        w = cls.w
        cls.tm_x = w.user_with("tm_x", preset="TEAM_MANAGER", team=w.x).user
        cls.keeper_x = w.user_with("keeper_x", preset="SCOREKEEPER", team=w.x).user
        cls.tm_y = w.user_with("tm_y", preset="TEAM_MANAGER", team=w.y).user
        cls.tm_z = w.user_with("tm_z", preset="TEAM_MANAGER", team=w.z).user
        cls.la_a = w.user_with("la_a", preset="LEAGUE_ADMIN", league=w.a).user
        cls.la_b = w.user_with("la_b", preset="LEAGUE_ADMIN", league=w.b).user
        cls.plain = User.objects.create_user("plain")
        # a team in league A that has no game on w.gd
        from gamedays.models import Team

        cls.q = Team.objects.create(name="Q", description="Q", location="x")
        cls.tm_q = w.user_with("tm_q", preset="TEAM_MANAGER", team=cls.q).user

    def setUp(self):
        pin_request_path_caches()
        shadow.flush()

    def scoring(self, mode):
        set_rollout(league="all", area="scoring", mode=mode)

    def as_user(self, user):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user)
        return client

    def as_referee(self, official=None):
        """A Moodle-only referee: a session with an acting official, no user."""
        client = Client(enforce_csrf_checks=True)
        session = client.session
        session[MOODLE_LOGGED_IN_USER] = (official or self.w.official).pk
        session.save()
        client.cookies["csrftoken"] = CSRF
        return client

    def post_events(self, client, game, body=None):
        return client.post(
            f"/api/game/{game.pk}/events",
            body or envelope(),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=CSRF,
        )


class TestEventWritesOn(ScoreBase):
    """``scoring`` on: the kernel decides every game write."""

    def setUp(self):
        super().setUp()
        self.scoring(ON)

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_the_officiating_team_scores(self):
        for user in (self.tm_x, self.keeper_x):
            response = self.post_events(
                self.as_user(user), self.w.g1, envelope(client_id=user.username)
            )
            assert response.status_code == HTTPStatus.CREATED, user
            event = GameEvent.objects.get(client_id=user.username)
            assert (event.author_id, event.official_id) == (user.pk, None)

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_teams_playing_the_gameday_score_every_game_of_it(self):
        # g3: X officiates, X and Y play; Z neither plays nor officiates it but
        # plays g1 and g2 on the same gameday. A per-game rule refuses Z (D46).
        g3 = self.w.game(self.w.gd, officials=self.w.x, plays=(self.w.x, self.w.y))
        response = self.post_events(self.as_user(self.tm_z), g3)
        assert response.status_code == HTTPStatus.CREATED
        # a team without a game on the gameday stays out
        response = self.post_events(
            self.as_user(self.tm_q), g3, envelope(client_id="c-2")
        )
        assert response.status_code == HTTPStatus.FORBIDDEN

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_another_team_and_another_league_are_refused(self):
        for user in (self.tm_q, self.la_b, self.plain):
            response = self.post_events(self.as_user(user), self.w.g1)
            assert response.status_code == HTTPStatus.FORBIDDEN, user
            assert response.json() == {"detail": REFUSED}
        assert not GameEvent.objects.exists()

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_the_league_admin_scores_and_the_anonymous_is_unauthenticated(self):
        assert self.post_events(self.as_user(self.la_a), self.w.g1).status_code == 201
        response = self.post_events(self.as_user(None), self.w.g1)
        assert response.status_code == HTTPStatus.UNAUTHORIZED

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_a_forged_league_is_ignored(self):
        # R58: the game decides the league, never the request's claim
        body = {**envelope(), "league": self.w.b.pk, "league_id": self.w.b.pk}
        assert (
            self.post_events(self.as_user(self.tm_x), self.w.g1, body).status_code
            == 201
        )
        assert (
            self.post_events(
                self.as_user(self.la_b), self.w.g1, {**body, "client_id": "c-2"}
            ).status_code
            == HTTPStatus.FORBIDDEN
        )

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_every_game_write_route_is_decided(self):
        game = self.w.g1
        client = self.as_user(self.tm_q)
        routes = [
            ("post", "/api/gamelog/%d" % game.pk, {"gameId": game.pk}),
            ("delete", "/api/gamelog/%d" % game.pk, {"sequence": 1}),
            ("put", f"/api/game/{game.pk}/setup", {}),
            ("put", f"/api/game/{game.pk}/officials", []),
            ("put", f"/api/game/{game.pk}/halftime", {}),
            ("put", f"/api/game/{game.pk}/finalize", {}),
            ("put", f"/api/game/{game.pk}/possession", {"team": "Y"}),
            ("put", f"/api/game/{game.pk}/score", {"half": 1, "home": 1, "away": 0}),
        ]
        for method, url, body in routes:
            if url.startswith("/api/gamelog") and method == "post":
                body = {
                    **body,
                    "team": "Y",
                    "event": [{"name": "Touchdown"}],
                    "half": 1,
                }
            response = getattr(client, method)(url, body, format="json")
            assert response.status_code == HTTPStatus.FORBIDDEN, (method, url)
            assert response.json() == {"detail": REFUSED}, url
        assert not TeamLog.objects.filter(gameinfo=game).exists()


class TestRefereeWrites(ScoreBase):
    """A Moodle-only referee signed up for the gameday (D30)."""

    def setUp(self):
        super().setUp()
        self.scoring(ON)
        self.signup = self.w.signup(self.w.gd)

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_a_signed_up_referee_scores_and_the_row_names_them(self):
        response = self.post_events(self.as_referee(), self.w.g1)
        assert response.status_code == HTTPStatus.CREATED
        event = GameEvent.objects.get(game=self.w.g1)
        assert (event.author_id, event.official_id) == (None, self.w.official.pk)
        rows = TeamLog.objects.filter(gameinfo=self.w.g1)
        assert rows.exists()
        assert {(r.author_id, r.official_id) for r in rows} == {
            (None, self.w.official.pk)
        }

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_a_referee_on_another_gameday_is_refused(self):
        response = self.post_events(self.as_referee(), self.w.g_other)
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.json() == {"detail": REFUSED}

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_a_removed_signup_ends_it_at_the_next_request(self):
        client = self.as_referee()
        assert self.post_events(client, self.w.g1).status_code == 201
        self.signup.delete()
        response = self.post_events(client, self.w.g1, envelope(client_id="c-2"))
        assert response.status_code == HTTPStatus.FORBIDDEN

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_without_a_csrf_token_the_referee_is_refused(self):
        client = self.as_referee()
        response = client.post(
            f"/api/game/{self.w.g1.pk}/events",
            envelope(),
            content_type="application/json",
        )
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert "CSRF" in response.json()["detail"]
        assert not GameEvent.objects.exists()

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_the_whole_game_start_succeeds_for_a_referee(self):
        client = self.as_referee()
        game = self.w.g1
        crew = client.put(
            f"/api/game/{game.pk}/officials",
            [{"position": "Referee", "name": "R Ef", "official": self.w.official.pk}],
            content_type="application/json",
            HTTP_X_CSRFTOKEN=CSRF,
        )
        assert crew.status_code == HTTPStatus.OK
        setup = client.put(
            f"/api/game/{game.pk}/setup",
            {"ctResult": "Gewonnen", "direction": "directionLeft", "fhPossession": "Y"},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=CSRF,
        )
        assert setup.status_code == HTTPStatus.OK, setup.content
        start = TeamLog.objects.get(gameinfo=game, sequence=0)
        assert (start.author_id, start.official_id) == (None, self.w.official.pk)

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_the_referee_undoes_their_own_row_only(self):
        client = self.as_referee()
        assert self.post_events(client, self.w.g1).status_code == 201
        row = TeamLog.objects.filter(gameinfo=self.w.g1).exclude(sequence=0).first()
        response = client.delete(
            f"/api/gamelog/{self.w.g1.pk}",
            {"team_log_id": row.pk},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=CSRF,
        )
        assert response.status_code == HTTPStatus.OK, response.content
        undo = GameEvent.objects.filter(game=self.w.g1, type="correction").get()
        assert (undo.author_id, undo.official_id) == (None, self.w.official.pk)
        # someone else's row: refused by the recorder rule
        other = TeamLog.objects.create(
            gameinfo=self.w.g1, sequence=9, event="Touchdown", half=1, author=self.tm_x
        )
        response = client.delete(
            f"/api/gamelog/{self.w.g1.pk}",
            {"team_log_id": other.pk},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=CSRF,
        )
        assert response.status_code == HTTPStatus.FORBIDDEN


class TestGameStart(ScoreBase):
    """ "Spiel starten": the crew PUT, then the setup PUT (#1634)."""

    def setUp(self):
        super().setUp()
        self.scoring(ON)

    def start(self, user, game):
        client = self.as_user(user)
        crew = client.put(
            f"/api/game/{game.pk}/officials",
            [{"position": "Referee", "name": "Someone"}],
            format="json",
        )
        setup = client.put(f"/api/game/{game.pk}/setup", {}, format="json")
        return crew, setup

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_the_officiating_tm_and_a_scorekeeper_start_the_game(self):
        for user, game in ((self.tm_x, self.w.g1), (self.keeper_x, self.w.g_other)):
            crew, setup = self.start(user, game)
            assert crew.status_code == HTTPStatus.OK, user
            assert setup.status_code == HTTPStatus.OK, setup.content

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_the_crew_put_needs_game_score(self):
        crew, setup = self.start(self.tm_q, self.w.g1)
        assert crew.status_code == HTTPStatus.FORBIDDEN
        assert setup.status_code == HTTPStatus.FORBIDDEN
        assert not GameOfficial.objects.filter(gameinfo=self.w.g1).exists()


class TestOff(ScoreBase):
    """``scoring`` off: today's answers, byte for byte."""

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_any_signed_in_user_writes_as_before(self):
        response = self.post_events(self.as_user(self.plain), self.w.g1)
        assert response.status_code == HTTPStatus.CREATED
        crew = self.as_user(self.plain).put(
            f"/api/game/{self.w.g1.pk}/officials",
            [{"position": "Referee", "name": "Someone"}],
            format="json",
        )
        assert crew.status_code == HTTPStatus.OK

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_the_anonymous_stays_unauthenticated(self):
        response = self.post_events(self.as_user(None), self.w.g1)
        assert response.status_code == HTTPStatus.UNAUTHORIZED

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_a_moodle_only_referee_is_refused_as_before(self):
        # declared diff: today 401 (no authenticator), now 403 (the referee is
        # authenticated as an official and the legacy class refuses them)
        self.w.signup(self.w.gd)
        response = self.post_events(self.as_referee(), self.w.g1)
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert not GameEvent.objects.exists()


class TestShadowCountsOnce(ScoreBase):
    """One write is one ``game.score`` decision in *shadow* (R2-5)."""

    def setUp(self):
        super().setUp()
        self.scoring(SHADOW)
        self.seen = []
        register_shadow(
            lambda actor, action, obj, league, legacy, new: self.seen.append(action)
        )
        self.addCleanup(shadow.install)

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_each_write_is_decided_once(self):
        client = self.as_user(self.tm_x)
        for url, body in (
            (f"/api/game/{self.w.g1.pk}/events", envelope()),
            (f"/api/game/{self.w.g1.pk}/score", {"half": 1, "home": 6, "away": 0}),
        ):
            self.seen.clear()
            method = client.post if url.endswith("events") else client.put
            assert method(url, body, format="json").status_code in (200, 201)
            assert self.seen == ["game.score"], url

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_shadow_keeps_the_legacy_answer(self):
        response = self.post_events(self.as_user(self.plain), self.w.g1)
        assert response.status_code == HTTPStatus.CREATED


class TestDecisionBudget(ScoreBase):
    """D48: the scoring check costs at most two cached queries plus the rows."""

    def request(self, user):
        from rest_framework.request import Request
        from rest_framework.authentication import SessionAuthentication
        from django.test import RequestFactory

        http = RequestFactory().put("/")
        http.user = user
        http._dont_enforce_csrf_checks = True
        request = Request(http, authenticators=[SessionAuthentication()])
        request.user
        request.parser_context = {"view": GameScoreAPIView()}
        return request

    def check(self, user, game):
        request = self.request(user)
        request.parser_context = {"view": GameScoreAPIView()}
        authorize_game_write(request, game)

    def test_off_reads_the_rollout_rows_only(self):
        with self.assertNumQueries(1):
            self.check(self.tm_q, self.w.g1.pk)

    def test_on_costs_the_grants_and_one_fact(self):
        self.scoring(ON)
        game = Gameinfo.objects.select_related("gameday").get(pk=self.w.g1.pk)
        # rollout rows, grants, the teams on the gameday (D46)
        with self.assertNumQueries(3):
            self.check(self.tm_z, game)

    def test_on_a_second_game_of_the_gameday_costs_nothing_more(self):
        self.scoring(ON)
        games = list(
            Gameinfo.objects.select_related("gameday").filter(
                pk__in=(self.w.g1.pk, self.w.g2.pk)
            )
        )
        request = self.request(self.tm_z)
        with self.assertNumQueries(3):  # rows, grants, the gameday's teams: cached
            for game in games:
                authorize_game_write(request, game)


class TestDeviceLock(ScoreBase):
    def setUp(self):
        super().setUp()
        GameSetup.objects.create(gameinfo=self.w.g1, device_id="phone-a")

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_on_the_league_admin_releases_and_a_team_manager_does_not(self):
        self.scoring(ON)
        url = f"/api/game/{self.w.g1.pk}/device"
        refused = self.as_user(self.tm_x).delete(url)
        assert refused.status_code == HTTPStatus.FORBIDDEN
        assert refused.json()["detail"] == (
            "Nur die Turnierleitung kann die Gerätesperre aufheben."
        )
        assert self.as_user(self.la_b).delete(url).status_code == HTTPStatus.FORBIDDEN
        assert self.as_user(self.la_a).delete(url).status_code == HTTPStatus.NO_CONTENT
        assert GameSetup.objects.get(gameinfo=self.w.g1).device_id == ""

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_on_the_setup_tells_the_league_admin_they_may_release(self):
        self.scoring(ON)
        url = f"/api/game/{self.w.g1.pk}/setup"
        for user, expected in ((self.la_a, True), (self.tm_x, False)):
            data = self.as_user(user).get(url, HTTP_X_SCORECARD_DEVICE="phone-b").json()
            assert data["can_release_lock"] is expected, user

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_off_staff_only_as_before(self):
        url = f"/api/game/{self.w.g1.pk}/device"
        assert self.as_user(self.la_a).delete(url).status_code == HTTPStatus.FORBIDDEN
        staff = User.objects.create_user("staff", is_staff=True)
        assert self.as_user(staff).delete(url).status_code == HTTPStatus.NO_CONTENT


class TestResetReleasesTheLock(ScoreBase):
    """A reset to Geplant frees the game where ``scoring`` is on (D33: off
    keeps today's behaviour, staff release locks)."""

    def setUp(self):
        super().setUp()
        Gameinfo.objects.filter(pk=self.w.g1.pk).update(status="1. Halbzeit")
        GameSetup.objects.create(gameinfo=self.w.g1, device_id="phone-a")
        self.staff = User.objects.create_user("staff", is_staff=True)

    def reset(self, status="Geplant"):
        response = self.as_user(self.staff).patch(
            f"/api/gameinfo/{self.w.g1.pk}/", {"status": status}, format="json"
        )
        assert response.status_code == HTTPStatus.OK, response.content
        return GameSetup.objects.get(gameinfo=self.w.g1).device_id

    # query-assertion-exempt: a full request through the middleware (see module docstring)
    def test_on_the_game_api_reset_releases_the_lock(self):
        self.scoring(ON)
        assert self.reset() == ""

    # query-assertion-exempt: a full request through the middleware (see module docstring)
    def test_on_another_status_keeps_the_lock(self):
        self.scoring(ON)
        assert self.reset("2. Halbzeit") == "phone-a"

    # query-assertion-exempt: a full request through the middleware (see module docstring)
    def test_off_and_shadow_a_reset_keeps_the_lock(self):
        assert self.reset() == "phone-a"
        self.scoring(SHADOW)
        assert self.reset() == "phone-a"

    def form(self, game):
        return {
            "DELETE": False,
            "standing": "A",
            "home": self.w.y,
            "away": self.w.z,
            "field": "1",
            "officials": self.w.x,
            "scheduled": game.scheduled,
            "gameStarted": None,
            "gameHalftime": None,
            "gameFinished": None,
            "fh_home": None,
            "sh_home": None,
            "fh_away": None,
            "sh_away": None,
        }

    def test_the_schedule_form_reset_releases_the_lock_where_on(self):
        game = Gameinfo.objects.select_related("gameday").get(pk=self.w.g1.pk)
        game.status = "Geplant"
        with self.assertNumQueries(11):  # off: + the rollout rows
            GamedayFormService(self.w.gd).handle_gameinfo_and_gameresult(
                self.form(game), game
            )
        assert GameSetup.objects.get(gameinfo=self.w.g1).device_id == "phone-a"
        self.scoring(ON)
        # on: + the locked status re-read and the release, in a savepoint
        with self.assertNumQueries(15):
            GamedayFormService(self.w.gd).handle_gameinfo_and_gameresult(
                self.form(game), game
            )
        assert GameSetup.objects.get(gameinfo=self.w.g1).device_id == ""


class TestFinishedGameCrew(ScoreBase):
    """Accepted narrowing (coordinator, 2026-12-11): the crew PUT is
    ``game.score``, so a finished game's crew is the league admin's."""

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_a_tm_cannot_write_a_finished_games_crew_the_la_can(self):
        self.scoring(ON)
        self.w.finish(self.w.g1)
        url = f"/api/game/{self.w.g1.pk}/officials"
        body = [{"position": "Referee", "name": "Someone"}]
        refused = self.as_user(self.tm_x).put(url, body, format="json")
        assert refused.status_code == HTTPStatus.FORBIDDEN
        allowed = self.as_user(self.la_a).put(url, body, format="json")
        assert allowed.status_code == HTTPStatus.OK


class TestAuthorOutlivesUsers(ScoreBase):
    # query-assertion-exempt: a user's delete cascades over every app's user FK, which other PRs add to
    def test_deleting_a_user_keeps_their_rows_authorless(self):
        row = TeamLog.objects.create(
            gameinfo=self.w.g1, sequence=1, event="Touchdown", half=1, author=self.plain
        )
        self.plain.delete()
        row.refresh_from_db()
        assert row.author_id is None


class TestRebuildKeepsTheReferee(ScoreBase):
    # query-assertion-exempt: a full request through the middleware (see module docstring)
    def test_a_rebuild_keeps_a_referee_row_theirs(self):
        self.scoring(ON)
        self.w.signup(self.w.gd)
        assert self.post_events(self.as_referee(), self.w.g1).status_code == 201
        rebuild_game(self.w.g1)
        rows = TeamLog.objects.filter(gameinfo=self.w.g1)
        assert {(r.author_id, r.official_id) for r in rows} == {
            (None, self.w.official.pk)
        }


class TestEveryWriterStoresTheReferee(ScoreBase):
    """``ActingOfficial`` never reaches a ``User`` FK: every writer stores
    ``official=<id>, author=None`` for a Moodle-only referee."""

    def setUp(self):
        super().setUp()
        self.scoring(ON)
        self.w.signup(self.w.gd)
        self.client = self.as_referee()

    def send(self, method, url, body):
        return getattr(self.client, method)(
            url, body, content_type="application/json", HTTP_X_CSRFTOKEN=CSRF
        )

    def referee_only(self, rows):
        assert rows, "nothing was written"
        assert {(r.author_id, r.official_id) for r in rows} == {
            (None, self.w.official.pk)
        }

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_the_legacy_gamelog_writer(self):
        response = self.send(
            "post",
            f"/api/gamelog/{self.w.g1.pk}",
            {
                "gameId": self.w.g1.pk,
                "team": "Y",
                "event": [{"name": "Touchdown", "player": 7}],
                "half": 1,
            },
        )
        assert response.status_code == HTTPStatus.CREATED, response.content
        self.referee_only(list(TeamLog.objects.filter(gameinfo=self.w.g1)))

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_halftime_finalize_and_the_score_edit(self):
        game = self.w.g1
        assert self.post_events(self.client, game).status_code == 201  # v2-owned
        Gameinfo.objects.filter(pk=game.pk).update(status="1. Halbzeit")
        assert self.send("put", f"/api/game/{game.pk}/halftime", {}).status_code == 200
        score = self.send(
            "put", f"/api/game/{game.pk}/score", {"half": 1, "home": 7, "away": 0}
        )
        assert score.status_code == HTTPStatus.OK, score.content
        Gameinfo.objects.filter(pk=game.pk).update(status="2. Halbzeit")
        assert self.send("put", f"/api/game/{game.pk}/finalize", {}).status_code == 200
        self.referee_only(list(TeamLog.objects.filter(gameinfo=game)))
        self.referee_only(list(GameEvent.objects.filter(game=game)))
        assert GameEvent.objects.filter(game=game, type="correction").exists()


class TestGamePicker(ScoreBase):
    """The v1 picker's list: by name while off, by the kernel once on."""

    def url(self, team):
        return f"/api/gameday/{self.w.gd.pk}/officials/{team}"

    def ids(self, response):
        assert response.status_code == HTTPStatus.OK
        return sorted(row["id"] for row in response.json())

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_off_the_name_filters(self):
        assert self.ids(self.as_user(self.plain).get(self.url("X"))) == [self.w.g1.pk]
        assert self.ids(self.as_user(self.plain).get(self.url("*"))) == sorted(
            [self.w.g1.pk, self.w.g2.pk]
        )

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_on_the_kernel_lists_the_whole_gameday_or_nothing(self):
        self.scoring(ON)
        both = sorted([self.w.g1.pk, self.w.g2.pk])
        assert self.ids(self.as_user(self.tm_z).get(self.url("tm_z"))) == both
        assert self.ids(self.as_user(self.tm_q).get(self.url("Q"))) == []
        assert self.ids(self.as_user(self.la_a).get(self.url("la_a"))) == both
        # "alle Spiele" stays the public list
        assert self.ids(self.as_user(self.tm_q).get(self.url("*"))) == both


class TestDeleteRules(ScoreBase):
    """The recorder rule of an undo, asked after the write's ``game.score``."""

    def test_who_may_delete_a_log_entry(self):
        from django.contrib.auth.models import AnonymousUser

        from gamedays.api.game_views import GameLogAPIView
        from gamedays.service.recorder import ActingOfficial

        game = self.w.g1
        row = TeamLog.objects.create(
            gameinfo=game, sequence=3, event="Touchdown", half=1, author=self.tm_x
        )
        staff = User.objects.create_user("staff", is_staff=True)
        can_seq = GameLogAPIView._can_delete_log_entry
        can_row = GameLogAPIView._can_delete_team_log
        with self.assertNumQueries(3):
            assert can_seq(AnonymousUser(), game, 3) is False
            assert can_seq(staff, game, 3) is True
            assert can_seq(self.w.author, game, 3) is True
            assert can_seq(self.tm_x, game, 3) is True
            assert can_seq(self.tm_y, game, 3) is False
            assert can_seq(ActingOfficial(self.w.official.pk), game, 3) is False
            assert can_row(AnonymousUser(), game, row) is False
            assert can_row(staff, game, row) is True
            assert can_row(self.w.author, game, row) is True
            assert can_row(self.tm_x, game, row) is True
            assert can_row(ActingOfficial(self.w.official.pk), game, row) is False


class TestWriteGuards(ScoreBase):
    def test_a_write_outside_a_view_fails_closed(self):
        from types import SimpleNamespace

        with self.assertNumQueries(0):
            with self.assertRaises(RuntimeError):
                authorize_game_write(SimpleNamespace(parser_context={}), self.w.g1)

    def test_the_recorder_of_a_request(self):
        from django.contrib.auth.models import AnonymousUser

        from gamedays.api.write_guards import recorder
        from gamedays.service.recorder import ActingOfficial
        from core.authz import Actor

        from django.test import RequestFactory
        from rest_framework.request import Request

        def request(user, official_id=None):
            drf = Request(RequestFactory().post("/"))
            drf.user = user
            # the actor DRF's authentication bound (``core.authz.drf.bound``)
            drf._authz_drf_bound = (Actor(user=user, official_id=official_id), None)
            return drf

        with self.assertNumQueries(0):
            assert recorder(request(self.tm_x)) is self.tm_x
            assert recorder(request(AnonymousUser(), 5)) == ActingOfficial(5)
            nobody = AnonymousUser()
            assert recorder(request(nobody)) is nobody


class TestCrewKeepsRealNames(ScoreBase):
    # query-assertion-exempt: a full request through the middleware (see module docstring)
    def test_a_masked_pick_is_stored_with_the_real_name(self):
        self.scoring(ON)
        set_rollout(league="all", area="officials", mode=ON)
        client = self.as_user(self.keeper_x)
        response = client.put(
            f"/api/game/{self.w.g1.pk}/officials",
            [
                {
                    "position": "Referee",
                    "name": "R**** E****",
                    "official": self.w.official.pk,
                },
                {"position": "Line Judge", "name": "Gast Name"},
            ],
            format="json",
        )
        assert response.status_code == HTTPStatus.OK
        names = dict(
            GameOfficial.objects.filter(gameinfo=self.w.g1).values_list(
                "position", "name"
            )
        )
        assert names == {"Referee": "R Ef", "Line Judge": "Gast Name"}
        # the answer shows what the caller may see (R38)
        shown = {row["position"]: row["name"] for row in response.json()}
        assert shown == {"Referee": "R**** E****", "Line Judge": "Gast Name"}
        by_la = self.as_user(self.la_a).put(
            f"/api/game/{self.w.g1.pk}/officials",
            [{"position": "Referee", "name": "R Ef", "official": self.w.official.pk}],
            format="json",
        )
        assert by_la.json()[0]["name"] == "R Ef"

    # query-assertion-exempt: a full request through the middleware (see module docstring)
    def test_a_partial_write_by_a_system_admin_is_audited(self):
        from access.models import AuditEvent

        self.scoring(ON)
        sa = self.w.user_with("sa", preset="SYSTEM_ADMIN").user
        response = self.as_user(sa).put(
            f"/api/game/{self.w.g1.pk}/officials",
            [
                {"position": "Referee", "name": "Someone"},
                {"position": "Line Judge", "official": "not-a-pk"},
            ],
            format="json",
        )
        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert GameOfficial.objects.filter(gameinfo=self.w.g1).count() == 2
        assert AuditEvent.objects.filter(action="game.score").count() == 1


@override_settings(AUTHZ_CONTEXT=True)
class TestActiveLeagueDoesNotChangeTheDecision(ScoreBase):
    """R58, with R3-2's rollout fix: the game decides the league. An active
    league (the session's, or a token request's header) other than the game's
    neither turns the check back to the legacy rule nor widens a grant."""

    def setUp(self):
        super().setUp()
        self.scoring(ON)

    def with_session_league(self, user, league):
        client = Client()
        client.force_login(user)
        session = client.session
        session[SESSION_KEY] = league.pk
        session.save()
        return client

    def with_token_league(self, user, league):
        from knox.models import AuthToken

        client = APIClient()
        token = AuthToken.objects.create(user)[1]
        client.credentials(HTTP_AUTHORIZATION=f"Token {token}", **{HEADER: league.slug})
        return client

    def score(self, client, client_id):
        return client.post(
            f"/api/game/{self.w.g1.pk}/events",
            envelope(client_id=client_id),
            content_type="application/json",
        )

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_another_session_league_does_not_admit_a_stranger(self):
        response = self.score(self.with_session_league(self.la_b, self.w.b), "s-1")
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.json() == {"detail": REFUSED}

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_another_token_league_does_not_admit_a_stranger(self):
        response = self.score(self.with_token_league(self.la_b, self.w.b), "t-1")
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.json() == {"detail": REFUSED}

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_another_active_league_keeps_the_officiating_team_in(self):
        for client, client_id in (
            (self.with_session_league(self.tm_x, self.w.b), "s-2"),
            (self.with_token_league(self.tm_x, self.w.b), "t-2"),
        ):
            assert self.score(client, client_id).status_code == HTTPStatus.CREATED


class TestSystemAdminWritesAreAudited(ScoreBase):
    """D5: every game write a system admin makes in a league whose
    ``scoring`` is on writes an ``AuditEvent``, in the write's transaction."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.sa = cls.w.user_with("sa", preset="SYSTEM_ADMIN").user

    def audited(self):
        from access.models import AuditEvent

        return list(
            AuditEvent.objects.order_by("pk").values_list("action", "scope_key")
        )

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_on_each_system_admin_write_is_recorded_once(self):
        self.scoring(ON)
        client = self.as_user(self.sa)
        game = self.w.g1
        GameSetup.objects.create(gameinfo=game, device_id="phone-a")
        league = f"league:{self.w.a.pk}"
        writes = (
            ("post", f"/api/game/{game.pk}/events", envelope(), "game.score"),
            (
                "put",
                f"/api/game/{game.pk}/score",
                {"half": 1, "home": 6, "away": 0},
                "game.score",
            ),
            (
                "put",
                f"/api/game/{game.pk}/officials",
                [{"position": "Referee", "name": "Someone"}],
                "game.score",
            ),
            ("delete", f"/api/game/{game.pk}/device", None, "game.release_lock"),
        )
        for method, url, body, action in writes:
            before = len(self.audited())
            response = getattr(client, method)(url, body, format="json")
            assert response.status_code < 300, (url, response.content)
            assert self.audited()[before:] == [(action, league)], url

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_a_league_admin_and_an_off_league_write_none(self):
        self.scoring(ON)
        assert self.post_events(self.as_user(self.la_a), self.w.g1).status_code == 201
        set_rollout(league="all", area="scoring", mode=OFF)
        response = self.post_events(
            self.as_user(self.sa), self.w.g1, envelope(client_id="c-2")
        )
        assert response.status_code == HTTPStatus.CREATED
        assert self.audited() == []

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_a_refused_write_records_nothing(self):
        self.scoring(ON)
        response = self.as_user(self.sa).put(
            f"/api/game/{self.w.g1.pk}/score", {"half": 3}, format="json"
        )
        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert self.audited() == []


class TestAConcurrentReplayIsNotAudited(ScoreBase):
    """A submission another request applied first writes nothing here, so it
    is no write to audit (D5) on either endpoint."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.sa = cls.w.user_with("sa", preset="SYSTEM_ADMIN").user

    def audited(self):
        from access.models import AuditEvent

        return AuditEvent.objects.count()

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_neither_endpoint_records_a_write_that_applied_nothing(self):
        from unittest import mock

        from gameevents.service.append import AppendOutcome
        from gameevents.service.projector import GameStateValue
        from gamedays.service.game_service import GameService

        self.scoring(ON)
        client = self.as_user(self.sa)
        game = self.w.g1
        log = GameService(game.pk).get_gamelog()
        with mock.patch.object(
            GameService, "create_gamelog_once", return_value=(log, False)
        ):
            response = client.post(
                f"/api/gamelog/{game.pk}",
                {
                    "gameId": game.pk,
                    "team": "Y",
                    "event": [{"name": "Touchdown"}],
                    "half": 1,
                },
                format="json",
            )
        assert response.status_code == HTTPStatus.OK
        outcome = AppendOutcome(state=GameStateValue(), applied=False, last_seq=0)
        with mock.patch("gameevents.api.views.append_submission", return_value=outcome):
            assert self.post_events(client, game).status_code == HTTPStatus.OK
        assert self.audited() == 0


class TestStatusWriterReopensOnlyForTheLeagueAdmin(ScoreBase):
    """D46 through the status writer: taking a game out of ``beendet`` (and so
    freeing its lock) is the league admin's."""

    def setUp(self):
        super().setUp()
        self.w.finish(self.w.g1)
        GameSetup.objects.create(gameinfo=self.w.g1, device_id="phone-a")

    def reopen(self, user):
        return self.as_user(user).patch(
            f"/api/gameinfo/{self.w.g1.pk}/", {"status": "Geplant"}, format="json"
        )

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_on_the_author_cannot_reopen_a_finished_game(self):
        self.scoring(ON)
        response = self.reopen(self.w.author)
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.json() == {"detail": REFUSED}
        game = Gameinfo.objects.get(pk=self.w.g1.pk)
        assert game.status == Gameinfo.STATUS_COMPLETED
        assert GameSetup.objects.get(gameinfo=game).device_id == "phone-a"

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_on_the_league_admin_reopens_and_frees_the_game(self):
        self.scoring(ON)
        staff_la = self.la_a
        staff_la.is_staff = True  # the status writer's own gate (gameday.edit, off)
        staff_la.save()
        assert self.reopen(staff_la).status_code == HTTPStatus.OK
        assert GameSetup.objects.get(gameinfo=self.w.g1).device_id == ""

    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_off_the_author_reopens_as_before(self):
        assert self.reopen(self.w.author).status_code == HTTPStatus.OK
        assert GameSetup.objects.get(gameinfo=self.w.g1).device_id == "phone-a"


class TestReviewEdgeCases(ScoreBase):
    # query-assertion-exempt: full requests through the middleware (see module docstring)
    def test_a_missing_game_lock_release_is_a_404_in_every_mode(self):
        staff = User.objects.create_user("staff", is_staff=True)
        for mode in (OFF, SHADOW, ON):
            self.scoring(mode)
            response = self.as_user(staff).delete("/api/game/999999/device")
            assert response.status_code == HTTPStatus.NOT_FOUND, mode

    # query-assertion-exempt: a full request through the middleware (see module docstring)
    def test_a_finalize_between_the_check_and_the_lock_is_a_409(self):
        from unittest import mock

        self.w.finish(self.w.g1)
        with mock.patch(
            "gamedays.api.game_views.finished_game_response", return_value=None
        ):
            response = self.as_user(self.tm_x).put(
                f"/api/game/{self.w.g1.pk}/score",
                {"half": 1, "home": 6, "away": 0},
                format="json",
            )
        assert response.status_code == HTTPStatus.CONFLICT
        assert response.json() == {"detail": "Dieses Spiel ist beendet."}

    # query-assertion-exempt: a full request through the middleware (see module docstring)
    def test_the_gamelog_json_does_not_publish_the_official(self):
        self.scoring(ON)
        self.w.signup(self.w.gd)
        assert self.post_events(self.as_referee(), self.w.g1).status_code == 201
        log = self.as_user(None).get(f"/api/gamelog/{self.w.g1.pk}").json()
        for key in ("teamlog_home", "teamlog_away"):
            for row in log.get(key, []):
                assert "official_id" not in row
                assert "author_id" in row


class TestResetReleaseRace(ScoreBase):
    def test_a_game_started_after_the_reset_keeps_its_lock(self):
        from gamedays.service.game_status import release_lock_if_planned

        self.scoring(ON)
        # the reset saved "Geplant", then a setup PUT started the game and
        # stored its device before the release ran
        GameSetup.objects.create(gameinfo=self.w.g1, device_id="phone-b")
        Gameinfo.objects.filter(pk=self.w.g1.pk).update(status="1. Halbzeit")
        stale = Gameinfo.objects.select_related("gameday").get(pk=self.w.g1.pk)
        stale.status = "Geplant"
        # rows, then the locked status re-read in a savepoint
        with self.assertNumQueries(4):
            assert release_lock_if_planned(stale) == 0
        assert GameSetup.objects.get(gameinfo=self.w.g1).device_id == "phone-b"
