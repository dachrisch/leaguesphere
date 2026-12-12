"""A transferred player is not reactivated — they are traded back.

A transfer closes the giving row with ``left_reason="team_change"``. Reactivating
that row would put one player on two rosters, so the action refuses and says what
to do instead.
"""

from datetime import date

from django.test import TestCase
from django.urls import reverse

from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import TeamFactory
from roster.constants import ROSTER_PLAYER_REACTIVATE
from roster.models import PlayerHistoryEntry, Playerlist
from roster.service.repositories.playerlist_repository import TEAM_CHANGE
from roster.service.transfer_service import TransferService
from roster.tests.setup_factories.db_setup_roster import DbSetupRoster


class TestTransferMarksATeamChange(TestCase):
    # query-assertion-exempt: asserts the leave state, not a budget
    def test_approving_a_transfer_closes_the_row_as_a_team_change(self):
        _, entry, _, _ = DbSetupRoster.create_playerlist_for_team()
        receiving = TeamFactory(name="Receiving Team")
        user = DBSetup().create_new_user("transfer-approver", is_staff=True)

        TransferService(entry, receiving, user=user).handle_transfer("approved")

        entry.refresh_from_db()
        assert entry.left_on == date.today()
        assert entry.left_reason == TEAM_CHANGE

    # query-assertion-exempt: asserts that the new row carries the season
    def test_the_receiving_row_keeps_the_season(self):
        _, entry, _, _ = DbSetupRoster.create_playerlist_for_team()
        receiving = TeamFactory(name="Receiving Team")
        user = DBSetup().create_new_user("transfer-approver-2", is_staff=True)

        TransferService(entry, receiving, user=user).handle_transfer("approved")

        moved = Playerlist.objects.get(team=receiving, player=entry.player)
        assert moved.season_id == entry.season_id


class TestReactivateRefusesATransferredPlayer(TestCase):
    # query-assertion-exempt: asserts the refusal and the unchanged row
    def test_a_transferred_row_stays_left(self):
        team, entry, _, _ = DbSetupRoster.create_playerlist_for_team()
        user = DBSetup().create_new_user(team.name, is_staff=False)
        entry.left_on = date(2026, 1, 15)
        entry.left_reason = TEAM_CHANGE
        entry.save(update_fields=["left_on", "left_reason"])
        self.client.force_login(user)

        response = self.client.post(
            reverse(ROSTER_PLAYER_REACTIVATE, kwargs={"pk": entry.pk}), follow=True
        )

        entry.refresh_from_db()
        assert response.status_code == 200
        assert entry.left_on is not None
        assert entry.left_reason == TEAM_CHANGE
        body = response.content.decode()
        assert "zurücktransferieren" in body
        assert not PlayerHistoryEntry.objects.filter(
            playerlist=entry, action="reactivated"
        ).exists()
