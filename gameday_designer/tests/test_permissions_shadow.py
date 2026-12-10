"""``IsOwnerOrStaff`` routes its staff half through ``decide()`` (R2-5).

A template has no league until R3-8, so no league switch reaches it: the
legacy answer decides in every mode and the comparison waits for R3-8.
"""

from types import SimpleNamespace

from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase

from access.service.rollout import set_rollout
from core.authz import SHADOW
from gameday_designer.permissions import IsOwnerOrStaff


class TestOwnerOrStaff(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user("owner")
        cls.staff = User.objects.create_user("staff", is_staff=True)
        cls.plain = User.objects.create_user("plain")

    def ask(self, user):
        request = RequestFactory().put("/")
        request.user = user
        template = SimpleNamespace(created_by_id=self.owner.pk, pk=1)
        return IsOwnerOrStaff().has_object_permission(request, None, template)

    def test_the_owner_needs_no_decision(self):
        with self.assertNumQueries(0):
            assert self.ask(self.owner) is True

    def test_staff_and_others_get_the_legacy_answer(self):
        set_rollout(league="all", area="all", mode=SHADOW)
        with self.assertNumQueries(1):  # the rollout rows
            assert self.ask(self.staff) is True
        with self.assertNumQueries(1):
            with self.assertNoLogs("authz.shadow", "WARNING"):
                assert self.ask(self.plain) is False
