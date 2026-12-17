"""The pre-D26 action dispatcher of ``TransferService`` (plan Phase 3).

The two-sided workflow itself is covered by ``test_transfer_workflow.py``;
this file keeps the old form action names working (release / league override /
reject) and is the query-asserted service contract.
"""

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from gamedays.tests.setup_factories.db_setup import DBSetup
from roster.models import Playerlist, PlayerlistTransfer
from roster.service.transfer_service import TransferService
from roster.tests.setup_factories.db_setup_roster import (
    DbSetupRoster,
    create_sideline_roles,
)


class TestTransferService(TestCase):
    def setUp(self):
        _, self.female, _, _ = DbSetupRoster.create_playerlist_for_team()
        self.transferred_team = DBSetup().create_teams(
            name="Transferred_Team", number_teams=1
        )[0]
        self.user = User.objects.first()

    def service(self):
        return TransferService(self.female, self.transferred_team, user=self.user)

    def test_handle_pending_releases_the_transfer(self):
        # +2: the target-season lookup for both teams decides the transfer season
        with self.assertNumQueries(12):
            self.service().handle_transfer("pending", confirmed=True)
        player_to_transfer = PlayerlistTransfer.objects.last()
        assert player_to_transfer.current_team == self.female
        assert player_to_transfer.new_team == self.transferred_team
        assert player_to_transfer.status == "pending"
        assert player_to_transfer.team_confirmed_at is not None
        assert player_to_transfer.initiated_by == self.user
        assert player_to_transfer.accepted_by is None
        assert player_to_transfer.approved_by is None
        assert player_to_transfer.approval_date is None

    def test_handle_approved_is_the_league_override_and_moves_the_player(self):
        PlayerlistTransfer.objects.create(
            current_team=self.female,
            new_team=self.transferred_team,
        )
        # 15: the history payload records the status change, not team names.
        with self.assertNumQueries(15):
            self.service().handle_transfer("approved")
        player_to_transfer = PlayerlistTransfer.objects.first()
        assert player_to_transfer.current_team == self.female
        assert player_to_transfer.new_team == self.transferred_team
        assert player_to_transfer.status == "approved"
        assert player_to_transfer.accepted_by is None
        assert player_to_transfer.approved_by == self.user
        business_day = timezone.localdate()
        assert player_to_transfer.approval_date.date() == timezone.now().date()
        assert Playerlist.objects.get(pk=self.female.pk).left_on == business_day
        transferred_team_playerlist = Playerlist.objects.filter(
            team=self.transferred_team
        )
        assert transferred_team_playerlist.count() == 1
        transferred_player = transferred_team_playerlist.first()
        assert transferred_player.player == self.female.player
        assert transferred_player.jersey_number is None
        assert transferred_player.joined_on == business_day

    def test_a_transfer_keeps_the_sideline_role(self):
        # (c): a sideline entry that changes team stays a sideline entry.
        from roster.models import SidelineRole

        create_sideline_roles()
        physio = SidelineRole.objects.get(name="Physio")
        sideline_row = Playerlist.objects.create(
            team=self.female.team,
            player=self.female.player,
            jersey_number=None,
            sideline_role=physio,
        )
        PlayerlistTransfer.objects.create(
            current_team=sideline_row, new_team=self.transferred_team
        )
        with self.assertNumQueries(16):
            TransferService(
                sideline_row, self.transferred_team, user=self.user
            ).handle_transfer("approved")
        moved = Playerlist.objects.filter(
            team=self.transferred_team, player=sideline_row.player
        ).latest("pk")
        assert moved.sideline_role == physio
        assert moved.jersey_number is None

    def test_handle_rejected_records_the_decider_and_moves_nothing(self):
        PlayerlistTransfer.objects.create(
            current_team=self.female,
            new_team=self.transferred_team,
        )
        with self.assertNumQueries(11):
            self.service().handle_transfer("rejected")
        player_to_transfer = PlayerlistTransfer.objects.first()
        assert player_to_transfer.status == "rejected"
        assert player_to_transfer.approved_by == self.user
        assert player_to_transfer.approval_date is not None
        assert Playerlist.objects.get(pk=self.female.pk).left_on is None
        assert Playerlist.objects.filter(team=self.transferred_team).exists() is False
