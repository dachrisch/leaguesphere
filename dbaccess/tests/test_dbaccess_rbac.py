"""Database access through ``dbaccess.request`` (R3-9): a system admin's,
on the platform ``misc`` switch; while it is off, staff only, as before."""

from http import HTTPStatus

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


class TestDbaccessGate(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.sa = cls.w.user_with("sa", preset="SYSTEM_ADMIN").user
        cls.staff = User.objects.create_user("staff", is_staff=True)

    def get(self, user=None):
        if user is not None:
            self.client.force_login(user)
        pin_request_path_caches()
        return self.client.get(reverse("dbaccess-list"))

    def test_off_staff_only(self):
        with self.assertNumQueries(21):
            response = self.get(self.sa)
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert self.get(self.staff).status_code == HTTPStatus.OK

    def test_on_the_system_admin_and_not_staff_alone(self):
        set_rollout(league="platform", area="misc", mode=ON)
        with self.assertNumQueries(25):
            response = self.get(self.sa)
        assert response.status_code == HTTPStatus.OK
        assert self.get(self.staff).status_code == HTTPStatus.FORBIDDEN

    def test_the_anonymous_go_to_the_login(self):
        with self.assertNumQueries(1):
            response = self.get()
        assert response.status_code == HTTPStatus.FOUND
        assert "/login/" in response.url
