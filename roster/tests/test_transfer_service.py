from datetime import datetime

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from gamedays.tests.setup_factories.db_setup import DBSetup
from roster.models import Playerlist, PlayerlistTransfer
from roster.service.transfer_service import TransferService
from roster.tests.setup_factories.db_setup_roster import DbSetupRoster


class TestTransferService(TestCase):
    def test_initialize_transfer(self):
        _, female, _, _ = DbSetupRoster.create_playerlist_for_team()
        transferred_team = DBSetup().create_teams(
            name="Transferred_Team", number_teams=1
        )[0]
        user = User.objects.first()
        transfer_service = TransferService(female, transferred_team, user=user)
        transfer_service.handle_transfer("pending")
        with self.assertNumQueries(1):
            assert PlayerlistTransfer.objects.count() == 1
        transferred_playerlist = PlayerlistTransfer.objects.all()
        player_to_transfer: PlayerlistTransfer = transferred_playerlist.last()
        assert player_to_transfer.current_team == female
        assert player_to_transfer.new_team == transferred_team
        assert player_to_transfer.status == "pending"
        assert player_to_transfer.approved_by is None
        assert player_to_transfer.approval_date is None

    def test_approve_transfer(self):
        _, female, _, _ = DbSetupRoster.create_playerlist_for_team()
        transferred_team = DBSetup().create_teams(
            name="Transferred_Team", number_teams=1
        )[0]
        user = User.objects.first()
        PlayerlistTransfer.objects.create(
            current_team=female,
            new_team=transferred_team,
        )
        transfer_service = TransferService(female, transferred_team, user=user)
        transfer_service.handle_transfer("approved")
        with self.assertNumQueries(1):
            player_to_transfer = PlayerlistTransfer.objects.first()
        assert player_to_transfer.current_team == female
        assert player_to_transfer.new_team == transferred_team
        assert player_to_transfer.status == "approved"
        business_day = timezone.localdate()
        assert player_to_transfer.approval_date.date() == timezone.now().date()
        assert Playerlist.objects.get(pk=female.pk).left_on == business_day
        transferred_team_playerlist = Playerlist.objects.filter(team=transferred_team)
        assert transferred_team_playerlist.count() == 1
        transferred_player = transferred_team_playerlist.first()
        assert transferred_player.player == female.player
        assert transferred_player.jersey_number is None
        assert transferred_player.joined_on == business_day

    def test_reject_transfer(self):
        _, female, _, _ = DbSetupRoster.create_playerlist_for_team()
        transferred_team = DBSetup().create_teams(
            name="Transferred_Team", number_teams=1
        )[0]
        user = User.objects.first()
        PlayerlistTransfer.objects.create(
            current_team=female,
            new_team=transferred_team,
        )
        transfer_service = TransferService(female, transferred_team, user=user)
        transfer_service.handle_transfer("rejected")
        with self.assertNumQueries(1):
            player_to_transfer = PlayerlistTransfer.objects.first()
        assert player_to_transfer.current_team == female
        assert player_to_transfer.new_team == transferred_team
        assert player_to_transfer.status == "rejected"
        assert player_to_transfer.approval_date.date() == timezone.now().date()
        assert Playerlist.objects.get(pk=female.pk).left_on is None
        transferred_team_playerlist = Playerlist.objects.filter(team=transferred_team)
        assert transferred_team_playerlist.exists() is False
