"""The roster PUT compares ``passcheck.run`` on the team's game (R2-5, R3-5)."""

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from access import shadow
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import SHADOW
from passcheck.api.urls import API_PASSCHECK_SERVICE_PLAYERS


class TestRosterPutShadow(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    def setUp(self):
        shadow.flush()

    # query-assertion-exempt: a full request; the decision's budget is asserted in access/tests/test_shadow.py and gamedays/tests/test_shadow_choke_points.py
    def test_shadow_keeps_the_legacy_answer_and_logs_the_kernels(self):
        set_rollout(league="all", area="all", mode=SHADOW)
        client = APIClient()
        client.force_authenticate(User.objects.get(pk=self.w.author.pk))
        url = reverse(
            API_PASSCHECK_SERVICE_PLAYERS,
            kwargs={"pk": self.w.x.pk, "gameday": self.w.gd.pk},
        )
        with self.assertLogs("authz.shadow", "WARNING") as logs:
            response = client.put(
                url, {"roster": [], "official_name": "Ref", "note": ""}, format="json"
            )
        assert response.status_code == 200  # the author may write today (R0-5)
        assert "kind=narrowing" in logs.output[0]
        assert "action=passcheck.run" in logs.output[0]
        # the game of the gameday in which X plays (R3-5: decided per game, D35)
        assert f"obj=Gameinfo:{self.w.g2.pk}" in logs.output[0]
