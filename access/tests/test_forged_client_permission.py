"""R6-1 (R60): the client's permission data is cosmetic; the server decides.

``packages/ls-client/src/permissions.ts`` reads ``/api/me/permissions/`` and
lets a UI hide what the user lacks. A client that forges that answer (claims
``gameday.edit`` it does not hold, in a header, the body or a token request's
league header) must still be refused by the endpoint itself.
"""

from django.contrib.auth.models import User
from django.test import TestCase
from knox.models import AuthToken

from access.models import SYSTEM, Grant
from access.tests.world import World
from gamedays.models import Gameday

PERMISSIONS = "/api/me/permissions/"
FORGED = {"league": "a", "actions": ["gameday.edit"], "teams": []}


class TestForgedClientPermission(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.user = User.objects.create_user("tm")
        Grant.objects.grant(cls.user, preset="TEAM_MANAGER", team=cls.w.x, by=SYSTEM)

    def setUp(self):
        self.client.get(PERMISSIONS)  # warm the db-guard and maintenance caches
        self.url = f"/api/gameday/{self.w.gd.pk}/"

    def assert_unchanged(self):
        assert Gameday.objects.get(pk=self.w.gd.pk).name == "gd"

    def test_the_server_says_the_user_lacks_the_action(self):
        self.client.force_login(self.user)
        # session, user, grants, the one UNION query
        with self.assertNumQueries(4):
            response = self.client.get(PERMISSIONS, {"league": "a"})
        assert response.status_code == 200
        assert "gameday.edit" not in response.json()["actions"]

    def test_a_forged_claim_on_a_session_request_is_403(self):
        self.client.force_login(self.user)
        with self.assertNumQueries(3):  # session, user, the gameday
            response = self.client.patch(
                self.url,
                {"name": "forged", "permissions": FORGED},
                content_type="application/json",
                HTTP_X_LEAGUESPHERE_PERMISSIONS="gameday.edit",
            )
        assert response.status_code == 403
        self.assert_unchanged()

    def test_a_forged_claim_on_a_token_request_is_403(self):
        _, token = AuthToken.objects.create(self.user)
        with self.assertNumQueries(
            3
        ):  # token with its user, knox expiry cleanup, gameday
            response = self.client.patch(
                self.url,
                {"name": "forged", "permissions": FORGED},
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Token {token}",
                HTTP_X_LEAGUESPHERE_LEAGUE="a",
                HTTP_X_LEAGUESPHERE_PERMISSIONS="gameday.edit",
            )
        assert response.status_code == 403
        self.assert_unchanged()
