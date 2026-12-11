"""R3-7: the pending transfers' player names through ``decide()``.

Moved from ``passcheck/tests`` in Phase R2 with the view it tests.
"""

from http import HTTPStatus

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from roster.tests.setup_factories.db_setup_roster import DbSetupRoster
from roster.constants import ROSTER_TRANSFER_LIST


class TestTransferListMasking(TestCase):
    def test_staff_reads_the_names_while_off(self):
        DbSetupRoster.create_player_transfer(2)
        self.client.force_login(
            User.objects.create_user("transfer-staff", is_staff=True)
        )
        pin_request_path_caches()
        # rollout rows, session, user, the league menu, the transfers and, per
        # transfer, its roster entry, player, person and two teams (the
        # template's pre-existing lookups)
        with self.assertNumQueries(15):
            response = self.client.get(reverse(ROSTER_TRANSFER_LIST))
        assert response.status_code == HTTPStatus.OK
        assert "****" not in response.content.decode()


class TestTransferListPerSide(TestCase):
    """Once ``rosters`` is on, either side's approvers read the names (D26)."""

    @classmethod
    def setUpTestData(cls):
        from access.tests.world import World
        from roster.tests.setup_factories.factories_roster import (
            PlayerlistFactory,
            PlayerlistTransferFactory,
        )

        cls.w = w = World()  # league A holds X and Y, league B holds Z
        PlayerlistTransferFactory(
            current_team=PlayerlistFactory(team=w.x), new_team=w.y
        )
        cls.users = {
            "giving": w.user_with("tm-x", preset="TEAM_MANAGER", team=w.x).user,
            "receiving": w.user_with("tm-y", preset="TEAM_MANAGER", team=w.y).user,
            "unrelated": w.user_with("tm-z", preset="TEAM_MANAGER", team=w.z).user,
            "la_a": w.user_with("la-a", preset="LEAGUE_ADMIN", league=w.a).user,
            "la_b": w.user_with("la-b", preset="LEAGUE_ADMIN", league=w.b).user,
        }

    def setUp(self):
        from access.service.rollout import set_rollout
        from core.authz import ON

        set_rollout(league="all", area="rosters", mode=ON)

    def login(self, who):
        self.client.force_login(self.users[who])
        pin_request_path_caches()

    def masked(self):
        response = self.client.get(reverse(ROSTER_TRANSFER_LIST))
        return "****" in response.content.decode()

    # rollout rows, session, user, grants, the transfer and its teams, roster
    # entry, player and person (the template's lookups), the receiving team's
    # current leagues, + the giving team's when the receiving side refused,
    # and the league menu: constant per team of the page, not per transfer
    def test_the_receiving_team_manager_reads(self):
        self.login("receiving")
        with self.assertNumQueries(12):
            masked = self.masked()
        assert masked is False

    def test_the_giving_team_manager_reads(self):
        self.login("giving")
        with self.assertNumQueries(13):
            masked = self.masked()
        assert masked is False

    def test_the_league_admin_of_either_side_reads(self):
        self.login("la_a")
        with self.assertNumQueries(12):
            masked = self.masked()
        assert masked is False

    def test_an_unrelated_team_manager_does_not(self):
        self.login("unrelated")
        with self.assertNumQueries(13):
            masked = self.masked()
        assert masked is True
        self.login("la_b")
        with self.assertNumQueries(13):
            masked = self.masked()
        assert masked is True
