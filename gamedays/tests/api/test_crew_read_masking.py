"""The scorecard's crew read masks officials by role (R3-7, W5 R5-3).

``GET /api/game/<pk>/officials`` answers linked officials' names. It used to
answer them to **any caller, anonymous included** (the hand-wired ``get`` is
gated only by ``IsAuthenticatedOrReadOnly``; whether that outer gate should
narrow is a separate decision - #2868). The masking decision is the same one
the PUT takes: ``officials.read_unmasked`` on the game (D37, X9, R38), with
today's "everyone sees names" as the legacy answer, so with the ``officials``
area *off* nothing changes.

While the area is *on*, a caller without the action gets the PUT's masked form
(``R****R****``); an unlinked row keeps the typed name, exactly like the PUT.
"""

from http import HTTPStatus

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from access.models import SYSTEM, Grant
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON, Actor
from gamedays.constants import API_GAME_OFFICIALS
from gamedays.models import GameOfficial
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.constants import MOODLE_LOGGED_IN_USER
from rest_framework.reverse import reverse

TYPED = "Typed Name"


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = w = World()
        cls.official = w.official  # first name "R", last name "Ef"
        cls.oc = w.user_with("oc", preset="OFFICIALS_COORDINATOR").user
        cls.la = w.user_with("la", preset="LEAGUE_ADMIN", league=w.a).user
        cls.tm = w.user_with("tm", preset="TEAM_MANAGER", team=w.x).user
        # a game.score holder without officials.read_unmasked: not signed up,
        # not on a team that plays, so the kernel refuses the names
        cls.scorer = User.objects.create_user("scorer")
        Grant.objects.grant(cls.scorer, action="game.score", league=w.a, by=SYSTEM)
        cls.linked = GameOfficial.objects.create(
            gameinfo=w.g1,
            official=cls.official,
            name="R Ef",
            position="Referee",
        )
        cls.typed = GameOfficial.objects.create(
            gameinfo=w.g1, official=None, name=TYPED, position="Side Judge"
        )
        cls.url = reverse(API_GAME_OFFICIALS, kwargs={"pk": w.g1.pk})

    def setUp(self):
        pin_request_path_caches()

    def mode(self, mode=ON):
        set_rollout(league=self.w.a, area="officials", mode=mode)
        pin_request_path_caches()

    def get(self, user=None):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user)
        return client.get(self.url)

    @staticmethod
    def names(response):
        return {row["position"]: row["name"] for row in response.data}

    @staticmethod
    def masked(first, last):
        """The PUT's masked form: each part obfuscated, space-joined (``_shown``)."""
        from core.serializer_utils import Obfuscator

        return " ".join(Obfuscator.obfuscate(part) for part in (first, last))


class TestOff(Base):
    def test_every_caller_sees_full_names_today(self):
        """Including anonymous: that is today's behaviour, unchanged (kind S)."""
        for user in (None, self.scorer, self.la):
            with self.assertNumQueries(4):
                response = self.get(user)
            assert response.status_code == HTTPStatus.OK
            assert self.names(response) == {"Referee": "R Ef", "Side Judge": TYPED}

    def _sql(self, user=None):
        with CaptureQueriesContext(connection) as queries:
            assert self.get(user).status_code == HTTPStatus.OK
        # normalize identifier quoting: MySQL uses `...`, SQLite "..."
        sql = " ".join(query["sql"] for query in queries.captured_queries)
        return len(queries.captured_queries), sql.replace("`", '"')

    def test_the_game_is_not_loaded_for_the_decision(self):
        """The lazy game stays unread while the area is off.

        The count alone would not prove it (a game load could replace another
        query), so this pins the statement shape: the full-row ``Gameinfo``
        select (``SELECT "gamedays_gameinfo"."id", ...``) is absent with the
        area off and present with it on - the positive control. The draft
        check's ``values()`` query reads three gameday columns and is not it.
        """
        count, sql = self._sql(self.scorer)
        assert count == 4
        full_row = 'SELECT "gamedays_gameinfo"."id"'
        assert full_row not in sql
        self.mode(ON)  # positive control: the decision loads the game now
        _, on_sql = self._sql(self.la)
        assert full_row in on_sql

    def test_a_missing_game_answers_an_empty_list(self):
        client = APIClient()
        url = reverse(API_GAME_OFFICIALS, kwargs={"pk": 999999})
        # the hidden-draft values() check, the rollout rows, the crew query
        with self.assertNumQueries(3):
            response = client.get(url)
        assert response.status_code == HTTPStatus.OK
        assert response.data == []


class TestOn(Base):
    def setUp(self):
        super().setUp()
        self.mode(ON)

    def test_anonymous_is_masked(self):
        with self.assertNumQueries(5):
            response = self.get()
        assert response.status_code == HTTPStatus.OK
        assert self.names(response) == {
            "Referee": self.masked("R", "Ef"),
            "Side Judge": TYPED,  # unlinked rows keep the typed name, as the PUT
        }

    def test_a_scorer_without_the_action_is_masked(self):
        response = self.get(self.scorer)
        assert response.status_code == HTTPStatus.OK
        assert self.names(response)["Referee"] == self.masked("R", "Ef")

    def test_the_league_admin_reads_the_names(self):
        # one more than the anonymous call: the authenticated actor loads its grants
        with self.assertNumQueries(6):
            response = self.get(self.la)
        assert self.names(response)["Referee"] == "R Ef"

    def test_the_department_reads_the_names(self):
        response = self.get(self.oc)
        assert self.names(response)["Referee"] == "R Ef"

    def test_the_officiating_teams_manager_reads_the_names(self):
        """D37: the TM of a team with a game on that day, unmasked."""
        response = self.get(self.tm)
        assert self.names(response)["Referee"] == "R Ef"

    def test_a_signed_up_referee_reads_the_names(self):
        """X9: a referee signed up for the gameday sees the crew's names."""
        self.w.signup(self.w.gd)  # the signup + a licence valid on its date
        client = APIClient()
        session = client.session
        session[MOODLE_LOGGED_IN_USER] = self.official.pk
        session.save()
        with self.assertNumQueries(7):
            response = client.get(self.url)
        assert response.status_code == HTTPStatus.OK
        assert self.names(response)["Referee"] == "R Ef"

    def test_the_payload_stays_flat_with_more_rows(self):
        """One bulk query for the licences, one join for the names: no N+1."""
        GameOfficial.objects.create(
            gameinfo=self.w.g1, official=None, name="Third", position="Field Judge"
        )
        with self.assertNumQueries(5):
            response = self.get()
        assert len(response.data) == 3
