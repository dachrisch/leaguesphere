"""``TemplateWrite`` decides a non-owner's template write once (R2-5, R3-8).

The owner needs no decision. Anyone else is one ``decide()`` on the template,
which follows its league's ``templates`` switch: in *shadow* the legacy answer
(staff) still decides, while the kernel is compared.
"""

from types import SimpleNamespace

from django.contrib.auth.models import User
from django.test import TestCase

from access.service.rollout import set_rollout
from core.authz import SHADOW
from core.authz.drf import CanPermission
from gameday_designer.models import ScheduleTemplate
from gameday_designer.permissions import StaffWrite, TemplateWrite
from gamedays.models import League
from gamedays.tests.test_shadow_choke_points import drf_request


def template_write():
    return TemplateWrite(
        share=CanPermission("template.share", per_object=True, legacy=StaffWrite),
        share_global=CanPermission(
            "template.share_global", per_object=True, legacy=StaffWrite
        ),
    )


class TestTemplateWrite(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user("owner")
        cls.staff = User.objects.create_user("staff", is_staff=True)
        cls.plain = User.objects.create_user("plain")
        cls.template = ScheduleTemplate.objects.create(
            name="t",
            num_teams=4,
            num_fields=1,
            sharing=ScheduleTemplate.SHARING_PRIVATE,
            league=League.objects.create(name="A"),
            created_by=cls.owner,
        )

    def ask(self, user):
        view = SimpleNamespace(action="update", detail=True)
        return template_write().has_object_permission(
            drf_request(user), view, self.template
        )

    def test_the_owner_needs_no_decision(self):
        with self.assertNumQueries(0):
            assert self.ask(self.owner) is True

    def test_staff_and_others_get_the_legacy_answer(self):
        set_rollout(league="all", area="all", mode=SHADOW)
        with self.assertNumQueries(2):  # the rollout rows, the grants (compared)
            assert self.ask(self.staff) is True
        with self.assertNumQueries(2):
            assert self.ask(self.plain) is False
