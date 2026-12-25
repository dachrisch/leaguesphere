"""Usage analytics through ``analytics.read`` (R3-9).

With the platform ``misc`` switch *on*, a ``SYSTEM_ADMIN`` reads everyone's
journeys, the adoption numbers, the sessions and the dashboard; staff without
the grant read only their own. *Off* keeps today's rule (staff).
"""

from http import HTTPStatus

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from journey.models import Journey
from journey.views import DASHBOARD_REFUSAL


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.sa = cls.w.user_with("sa", preset="SYSTEM_ADMIN").user
        cls.staff = User.objects.create_user("staff", is_staff=True)
        cls.plain = User.objects.create_user("plain")
        Journey.objects.create(user=cls.plain)
        Journey.objects.create(user=cls.staff)

    def setUp(self):
        pin_request_path_caches()

    def on(self):
        set_rollout(league="platform", area="misc", mode=ON)
        pin_request_path_caches()

    def api(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client


class TestJourneys(Base):
    def test_off_staff_sees_every_journey(self):
        with self.assertNumQueries(4):
            response = self.api(self.staff).get("/api/journey/journeys/")
        assert len(response.data) == 2
        assert len(self.api(self.sa).get("/api/journey/journeys/").data) == 0

    def test_on_the_system_admin_sees_every_journey_and_staff_its_own(self):
        self.on()
        with self.assertNumQueries(5):
            response = self.api(self.sa).get("/api/journey/journeys/")
        assert len(response.data) == 2
        assert len(self.api(self.staff).get("/api/journey/journeys/").data) == 1
        events = self.api(self.sa).get("/api/journey/events/?journey=1&event_name=x")
        assert events.status_code == HTTPStatus.OK

    def test_on_adoption_and_sessions_are_the_system_admins(self):
        self.on()
        with self.assertNumQueries(2):
            response = self.api(self.staff).get("/api/journey/events/adoption/")
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.data == {"detail": "Zugriff verweigert."}
        assert self.api(self.sa).get("/api/journey/events/adoption/").status_code == 200
        sessions = self.api(self.sa).get("/api/journey/journeys/sessions/")
        assert sessions.status_code == HTTPStatus.OK
        refused = self.api(self.staff).get("/api/journey/journeys/sessions/")
        assert refused.status_code == HTTPStatus.FORBIDDEN


class TestWrites(Base):
    """Reading everyone's rows is ``analytics.read``; changing or deleting
    another user's is ``platform.configure`` (a system admin's)."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.reader = cls.w.user_with("reader", action="analytics.read").user

    def test_on_a_reader_reads_everyones_but_deletes_only_their_own(self):
        self.on()
        others = Journey.objects.get(user=self.plain)
        client = self.api(self.reader)
        assert len(client.get("/api/journey/journeys/").data) == 2
        with self.assertNumQueries(2):
            response = client.delete(f"/api/journey/journeys/{others.pk}/")
        assert response.status_code == HTTPStatus.NOT_FOUND
        assert Journey.objects.filter(pk=others.pk).exists()
        # ``platform.configure`` follows the platform ``admin`` switch; it needs
        # two active SYSTEM_ADMIN grants before it can go on (R4-6)
        self.w.user_with("sa2", preset="SYSTEM_ADMIN")
        set_rollout(league="platform", area="admin", mode=ON)
        deleted = self.api(self.sa).delete(f"/api/journey/journeys/{others.pk}/")
        assert deleted.status_code == HTTPStatus.NO_CONTENT

    def test_off_staff_still_delete_others(self):
        others = Journey.objects.get(user=self.plain)
        with self.assertNumQueries(4):
            response = self.api(self.staff).delete(
                f"/api/journey/journeys/{others.pk}/"
            )
        assert response.status_code == HTTPStatus.NO_CONTENT


class TestDashboard(Base):
    def get(self, user):
        self.client.force_login(user)
        pin_request_path_caches()
        return self.client.get("/api/journey/dashboard/")

    def test_off_a_refusal_keeps_its_plain_text(self):
        with self.assertNumQueries(20):
            response = self.get(self.sa)
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.content.decode() == str(DASHBOARD_REFUSAL)

    def test_another_refusal_is_not_turned_into_the_dashboards(self):
        from unittest.mock import patch

        from django.core.exceptions import PermissionDenied
        from django.views.generic import TemplateView

        with patch.object(TemplateView, "get", side_effect=PermissionDenied("x")):
            with self.assertNumQueries(22):
                response = self.get(self.staff)
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.content.decode() != str(DASHBOARD_REFUSAL)

    def test_on_the_system_admin_opens_it(self):
        self.on()
        with self.assertNumQueries(22):
            response = self.get(self.sa)
        assert response.status_code == HTTPStatus.OK
        refused = self.get(self.staff)
        assert refused.status_code == HTTPStatus.FORBIDDEN
        assert refused.content.decode() == str(DASHBOARD_REFUSAL)
