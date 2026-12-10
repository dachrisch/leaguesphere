"""R6-1 (R60): the client's permission data is cosmetic; the server decides.

``packages/ls-client/src/permissions.ts`` reads ``/api/me/permissions/`` and
lets a UI hide what the user lacks. The module sends no permission to the
server (vitest pins that); this shows the other half: a client that believes it
holds ``gameday.edit`` (a forged answer, also sent along in a header and the
body) is refused by the endpoint itself, while the same request from someone
the server does allow goes through, so the 403 is the server's decision and not
a broken request.
"""

from django.contrib.auth.models import User
from django.test import TestCase
from knox.models import AuthToken

from access.models import SYSTEM, Grant
from access.tests.world import World
from gamedays.models import Gameday
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches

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
        pin_request_path_caches()  # fresh for the counted request, whatever ran before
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
        # session, user, the gameday, the rollout rows (R2-5's lookup at the choke point)
        with self.assertNumQueries(4):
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
        # token with its user, knox expiry cleanup, gameday, the rollout rows (R2-5)
        with self.assertNumQueries(4):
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

    def test_control_the_same_request_from_the_author_goes_through(self):
        self.client.force_login(self.w.author)
        # session, user, gameday, the rollout rows (R2-5), the update in a
        # savepoint, its resource urls
        with self.assertNumQueries(8):
            response = self.client.patch(
                self.url,
                {"name": "renamed", "permissions": FORGED},
                content_type="application/json",
                HTTP_X_LEAGUESPHERE_PERMISSIONS="gameday.edit",
            )
        assert response.status_code == 200, response.content
        assert Gameday.objects.get(pk=self.w.gd.pk).name == "renamed"
