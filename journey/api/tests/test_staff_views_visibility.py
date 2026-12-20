"""The journey staff views by grant (R5-3; R3-9 for the rest).

R3-9 gated ``adoption``, ``sessions`` and the dashboard with
``analytics.read``. ``stats`` - the aggregate counts over everybody's events -
still answered any signed-in user, so R5-3 closes it: with the platform
``misc`` area *on* it needs the grant, and while the area is *off* it answers
as before (legacy: any authenticated user).

The views are DRF endpoints of ``journey/views.py``, hence this file lives with
the other API tests (``journey/tests.py`` is over the source-size ratchet).
"""

from django.contrib.auth.models import User
from rest_framework.test import APITestCase
from knox.models import AuthToken

from access.service.rollout import set_rollout
from access.tests.world import World
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from journey.models import Journey, JourneyEvent

STATS = "/api/journey/events/stats/"
ADOPTION = "/api/journey/events/adoption/"
SESSIONS = "/api/journey/journeys/sessions/"


class JourneyStaffViewsByGrantTest(APITestCase):
    def setUp(self):
        self.w = World()
        self.regular = User.objects.create_user(username="regular", password="pass")
        self.staff = User.objects.create_user(
            username="staff", password="pass", is_staff=True
        )
        self.sysadmin = self.w.user_with("sa", preset="SYSTEM_ADMIN").user
        journey = Journey.objects.create(user=self.regular)
        JourneyEvent.objects.create(
            journey=journey, event_name="gameday_designer_opened"
        )
        self.tokens = {
            user.username: AuthToken.objects.create(user)[1]
            for user in (self.regular, self.staff, self.sysadmin)
        }

    def get(self, user, path):
        pin_request_path_caches()
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Token {self.tokens[user.username]}"
        )
        return self.client.get(path)

    def test_off_stats_answers_any_signed_in_user(self):
        # knox token auth, the switch rows, the two aggregate queries
        with self.assertNumQueries(5):
            response = self.get(self.regular, STATS)
        assert response.status_code == 200
        assert response.data["total_events"] == 1
        assert self.get(self.staff, STATS).status_code == 200

    def test_on_stats_is_the_grants(self):
        set_rollout(league="all", area="misc", mode="on")
        with self.assertNumQueries(4):  # the refusal costs no event query
            refused = self.get(self.regular, STATS)
        assert refused.status_code == 403
        # staff without a grant is the intended narrowing of R3-9's rule
        assert self.get(self.staff, STATS).status_code == 403
        with self.assertNumQueries(6):  # grant, then the two count queries
            response = self.get(self.sysadmin, STATS)
        assert response.status_code == 200
        assert response.data["total_events"] == 1

    def test_on_adoption_and_sessions_need_the_grant(self):
        set_rollout(league="all", area="misc", mode="on")
        with self.assertNumQueries(4):
            assert self.get(self.staff, ADOPTION).status_code == 403
        with self.assertNumQueries(5):  # no roster build: the dedicated section owns it
            assert self.get(self.sysadmin, ADOPTION).status_code == 200
        with self.assertNumQueries(4):
            assert self.get(self.staff, SESSIONS).status_code == 403
        with self.assertNumQueries(7):
            assert self.get(self.sysadmin, SESSIONS).status_code == 200
