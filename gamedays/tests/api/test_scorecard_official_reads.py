"""The scorecard's reads: today's access plus the acting referee (R6-5, D30).

``GET /api/game/<id>/summary`` and ``GET /api/game/<id>/roster`` are the field
app's own reads. They were ``IsAuthenticated``, which refuses a Moodle-only
referee (D16) — even though that referee may score the game (D30) and needs
both reads before the first write. With ``scoring`` *on*, a referee signed up
for the gameday reads them; nobody else's access changes. *Off* answers as
before, the referee's 401 included, so the wave stays a zero-diff for every
other caller.

Full requests run through the middleware, whose reads differ by database (the
session, the db guard), so their query budget is asserted where the decision is
made (the kernel tests) and these request tests are exempt.

Refs plan R6-5; R3-4's D30 referee; the §1.1 masking check for the crew read.
"""

from http import HTTPStatus

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from rest_framework.test import APIClient

from access import shadow
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON, SHADOW, register_shadow
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.constants import MOODLE_LOGGED_IN_USER

CSRF = "a" * 32
REFUSED = "Du hast keine Berechtigung für diese Aktion."


class ScorecardReadsBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        # A Django account with no grant at all: today's ``IsAuthenticated``
        # reader, whose access must not change.
        cls.plain = User.objects.create_user("plain-reader")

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

    def summary(self, client, game=None):
        return client.get(f"/api/game/{(game or self.w.g1).pk}/summary")

    def roster(self, client, game=None):
        return client.get(f"/api/game/{(game or self.w.g1).pk}/roster")

    def both(self, client, game=None):
        return self.summary(client, game), self.roster(client, game)


class TestScoringOn(ScorecardReadsBase):
    """``scoring`` on: the signed-up referee reads, everyone else as before."""

    def setUp(self):
        super().setUp()
        self.scoring(ON)

    # query-assertion-exempt: full requests through the middleware (see module docstring); the query budget lives in the kernel's decision tests, as in test_game_score.py
    def test_a_signed_up_referee_reads_summary_and_roster(self):
        self.w.signup(self.w.gd)

        summary, roster = self.both(self.as_referee())

        assert summary.status_code == HTTPStatus.OK, summary.content
        assert roster.status_code == HTTPStatus.OK, roster.content
        assert summary.json()["game"]["id"] == self.w.g1.pk

    # query-assertion-exempt: full requests through the middleware (see module docstring); the query budget lives in the kernel's decision tests, as in test_game_score.py
    def test_a_referee_without_a_signup_is_refused(self):
        summary, roster = self.both(self.as_referee())

        for response in (summary, roster):
            assert response.status_code == HTTPStatus.FORBIDDEN
            assert response.json() == {"detail": REFUSED}

    # query-assertion-exempt: full requests through the middleware (see module docstring); the query budget lives in the kernel's decision tests, as in test_game_score.py
    def test_a_referee_signed_up_for_another_gameday_is_refused(self):
        self.w.signup(self.w.other_gd)

        summary, roster = self.both(self.as_referee())

        assert summary.status_code == HTTPStatus.FORBIDDEN
        assert roster.status_code == HTTPStatus.FORBIDDEN

    # query-assertion-exempt: full requests through the middleware (see module docstring); the query budget lives in the kernel's decision tests, as in test_game_score.py
    def test_a_django_account_without_the_action_keeps_reading(self):
        # nobody else's access changes: no grant, still the scorecard's reader
        summary, roster = self.both(self.as_user(self.plain))

        assert summary.status_code == HTTPStatus.OK
        assert roster.status_code == HTTPStatus.OK

    # query-assertion-exempt: full requests through the middleware (see module docstring); the query budget lives in the kernel's decision tests, as in test_game_score.py
    def test_the_anonymous_stays_refused(self):
        summary, roster = self.both(self.as_user(None))

        assert summary.status_code == HTTPStatus.UNAUTHORIZED
        assert roster.status_code == HTTPStatus.UNAUTHORIZED

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: full requests through the middleware (see module docstring); the query budget lives in the kernel's decision tests, as in test_game_score.py
    def test_the_refusal_offers_an_access_request_where_people_is_on(self):
        set_rollout(league="all", area="people", mode=ON)

        summary, _ = self.both(self.as_referee())

        assert summary.status_code == HTTPStatus.FORBIDDEN
        assert summary.json() == {
            "detail": REFUSED,
            "action": "game.score",
            "scope": f"league:{self.w.a.pk}",
        }


class TestScoringOff(ScorecardReadsBase):
    """``scoring`` off (and shadow): every caller answers as before."""

    # query-assertion-exempt: full requests through the middleware (see module docstring); the query budget lives in the kernel's decision tests, as in test_game_score.py
    def test_a_referee_is_not_authenticated_as_before(self):
        self.w.signup(self.w.gd)

        summary, roster = self.both(self.as_referee())

        # The declared nuance of R6-5: the view now knows the official's
        # session, so *off* answers the status it always got — 401 (it was
        # never authenticated for this view before the gate existed).
        assert summary.status_code == HTTPStatus.UNAUTHORIZED
        assert roster.status_code == HTTPStatus.UNAUTHORIZED

    # query-assertion-exempt: full requests through the middleware (see module docstring); the query budget lives in the kernel's decision tests, as in test_game_score.py
    def test_a_django_account_keeps_reading(self):
        summary, roster = self.both(self.as_user(self.plain))

        assert summary.status_code == HTTPStatus.OK
        assert roster.status_code == HTTPStatus.OK

    # query-assertion-exempt: full requests through the middleware (see module docstring); the query budget lives in the kernel's decision tests, as in test_game_score.py
    def test_shadow_keeps_the_legacy_answer_and_compares(self):
        self.scoring(SHADOW)
        self.w.signup(self.w.gd)
        seen = []
        register_shadow(
            lambda actor, action, obj, league, legacy, new: seen.append(
                (action, legacy, new)
            )
        )
        self.addCleanup(shadow.install)

        summary, roster = self.both(self.as_referee())

        assert summary.status_code == HTTPStatus.UNAUTHORIZED
        assert roster.status_code == HTTPStatus.UNAUTHORIZED
        # both reads compared once, and the kernel would allow the D30 referee
        assert [action for action, _, _ in seen] == ["game.score", "game.score"]
        assert [new for _, _, new in seen] == [True, True]
