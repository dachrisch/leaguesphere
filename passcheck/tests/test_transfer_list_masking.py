"""R3-7: the pending transfers' player names through ``decide()``."""

from http import HTTPStatus

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from passcheck.tests.setup_factories.db_setup_passcheck import DbSetupPasscheck
from passcheck.urls import PASSCHECK_TRANSFER_LIST


class TestTransferListMasking(TestCase):
    def test_staff_reads_the_names_while_off(self):
        DbSetupPasscheck.create_player_transfer(2)
        self.client.force_login(
            User.objects.create_user("transfer-staff", is_staff=True)
        )
        pin_request_path_caches()
        # rollout rows, session, user, the league menu, the transfers and, per
        # transfer, its roster entry, player, person and two teams (the
        # template's pre-existing lookups)
        with self.assertNumQueries(15):
            response = self.client.get(reverse(PASSCHECK_TRANSFER_LIST))
        assert response.status_code == HTTPStatus.OK
        assert "****" not in response.content.decode()
