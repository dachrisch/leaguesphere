"""A team change is a transfer, not a leave — and a transfer locks the row.

Choosing "Hat das Team gewechselt" as the leave reason must open the transfer
flow instead of closing the row: a leave recorded for a team change has no
receiving team and would lock the player out of reactivation. The reactivate
guard follows the *actual* transfer, so a row that was closed by a team-change
leave without a transfer can still be brought back.
"""

from datetime import date, datetime
from datetime import timezone as dt_timezone
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import TeamFactory
from roster.constants import (
    ROSTER_LIST,
    ROSTER_PLAYER_LEAVE,
    ROSTER_PLAYER_REACTIVATE,
    ROSTER_PLAYER_TRANSFER,
)
from roster.models import PlayerHistoryEntry, Playerlist, PlayerlistTransfer
from roster.service.repositories.playerlist_repository import TEAM_CHANGE
from roster.service.transfer_service import TransferService
from roster.tests.setup_factories.db_setup_roster import DbSetupRoster

# 2026-01-01 23:30 UTC is already 2026-01-02 in Berlin: the window where the
# UTC clock and the German business date disagree.
AFTER_UTC_MIDNIGHT = datetime(2026, 1, 1, 23, 30, tzinfo=dt_timezone.utc)
BERLIN_NEXT_DAY = date(2026, 1, 2)


class TestTransferMarksATeamChange(TestCase):
    def _approved_transfer(self, receiving, user):
        service = TransferService(self.entry, receiving, user=user)
        service.initiate(confirmed=True)
        return service.league_approve()

    # query-assertion-exempt: asserts the leave state, not a budget
    def test_approving_a_transfer_closes_the_row_as_a_team_change(self):
        _, self.entry, _, _ = DbSetupRoster.create_playerlist_for_team()
        receiving = TeamFactory(name="Receiving Team")
        user = DBSetup().create_new_user("transfer-approver", is_staff=True)

        with mock.patch("django.utils.timezone.now", return_value=AFTER_UTC_MIDNIGHT):
            self._approved_transfer(receiving, user)

        self.entry.refresh_from_db()
        assert self.entry.left_on == BERLIN_NEXT_DAY
        assert self.entry.left_reason == TEAM_CHANGE

    # query-assertion-exempt: asserts that the new row carries the season
    def test_the_receiving_row_keeps_the_season(self):
        _, self.entry, _, _ = DbSetupRoster.create_playerlist_for_team()
        receiving = TeamFactory(name="Receiving Team")
        user = DBSetup().create_new_user("transfer-approver-2", is_staff=True)

        self._approved_transfer(receiving, user)

        moved = Playerlist.objects.get(team=receiving, player=self.entry.player)
        assert moved.season_id == self.entry.season_id


class TestLeaveWithTeamChangeOpensTheTransfer(TestCase):
    def setUp(self):
        self.team, self.entry, _, _ = DbSetupRoster.create_playerlist_for_team()
        self.user = DBSetup().create_new_user(self.team.name, is_staff=False)
        self.client.force_login(self.user)

    # query-assertion-exempt: asserts the redirect target
    def test_choosing_team_change_redirects_to_the_transfer_form(self):
        response = self.client.post(
            reverse(ROSTER_PLAYER_LEAVE, kwargs={"pk": self.entry.pk}),
            {"reason": TEAM_CHANGE},
        )
        assert response.status_code == 302
        assert response.url == reverse(
            ROSTER_PLAYER_TRANSFER, kwargs={"pk": self.entry.pk}
        )

    # query-assertion-exempt: asserts that nothing was written
    def test_choosing_team_change_does_not_close_the_row(self):
        self.client.post(
            reverse(ROSTER_PLAYER_LEAVE, kwargs={"pk": self.entry.pk}),
            {"reason": TEAM_CHANGE},
        )
        self.entry.refresh_from_db()
        assert self.entry.left_on is None
        assert self.entry.left_reason == ""
        assert not PlayerHistoryEntry.objects.filter(playerlist=self.entry).exists()

    # query-assertion-exempt: asserts that a real leave still works
    def test_retiring_still_closes_the_row(self):
        with mock.patch("django.utils.timezone.now", return_value=AFTER_UTC_MIDNIGHT):
            response = self.client.post(
                reverse(ROSTER_PLAYER_LEAVE, kwargs={"pk": self.entry.pk}),
                {"reason": "retired"},
            )
        self.entry.refresh_from_db()
        assert response.status_code == 302
        assert self.entry.left_on == BERLIN_NEXT_DAY
        assert self.entry.left_reason == "retired"


class TestReactivateRefusesATransferredPlayer(TestCase):
    def _closed_row(self):
        team, entry, _, _ = DbSetupRoster.create_playerlist_for_team()
        entry.left_on = date(2026, 1, 15)
        entry.left_reason = TEAM_CHANGE
        entry.save(update_fields=["left_on", "left_reason"])
        user = DBSetup().create_new_user(team.name, is_staff=False)
        self.client.force_login(user)
        return entry

    # query-assertion-exempt: asserts the refusal and the unchanged row
    def test_an_approved_transfer_keeps_the_row_left(self):
        entry = self._closed_row()
        PlayerlistTransfer.objects.create(
            current_team=entry,
            new_team=TeamFactory(name="Moved To"),
            status="approved",
        )

        response = self.client.post(
            reverse(ROSTER_PLAYER_REACTIVATE, kwargs={"pk": entry.pk}), follow=True
        )

        entry.refresh_from_db()
        assert response.status_code == 200
        assert entry.left_on is not None
        assert entry.left_reason == TEAM_CHANGE
        assert "zurücktransferieren" in response.content.decode()
        assert not PlayerHistoryEntry.objects.filter(
            playerlist=entry, action="reactivated"
        ).exists()

    # query-assertion-exempt: asserts the rendered reactivate button, not a budget
    def test_the_roster_hides_reactivate_for_an_approved_transfer(self):
        entry = self._closed_row()
        PlayerlistTransfer.objects.create(
            current_team=entry,
            new_team=TeamFactory(name="Moved To"),
            status="approved",
        )

        body = self.client.get(
            reverse(ROSTER_LIST, kwargs={"pk": entry.team_id})
        ).content.decode()

        assert reverse(ROSTER_PLAYER_REACTIVATE, kwargs={"pk": entry.pk}) not in body

    # query-assertion-exempt: asserts the rendered reactivate button, not a budget
    def test_the_roster_hides_reactivate_for_a_transferred_row_without_team_change_reason(
        self,
    ):
        entry = self._closed_row()
        entry.left_reason = ""
        entry.save(update_fields=["left_reason"])
        PlayerlistTransfer.objects.create(
            current_team=entry,
            new_team=TeamFactory(name="Moved To"),
            status="approved",
        )

        body = self.client.get(
            reverse(ROSTER_LIST, kwargs={"pk": entry.team_id})
        ).content.decode()

        assert reverse(ROSTER_PLAYER_REACTIVATE, kwargs={"pk": entry.pk}) not in body

    # query-assertion-exempt: asserts the rendered reactivate button, not a budget
    def test_the_roster_keeps_reactivate_for_a_team_change_without_transfer(self):
        entry = self._closed_row()

        body = self.client.get(
            reverse(ROSTER_LIST, kwargs={"pk": entry.team_id})
        ).content.decode()

        assert reverse(ROSTER_PLAYER_REACTIVATE, kwargs={"pk": entry.pk}) in body

    # query-assertion-exempt: asserts that the player comes back
    def test_a_team_change_leave_without_a_transfer_can_be_reactivated(self):
        # a leave recorded before the transfer flow took over: no receiving team,
        # so the row must not stay locked
        entry = self._closed_row()

        response = self.client.post(
            reverse(ROSTER_PLAYER_REACTIVATE, kwargs={"pk": entry.pk})
        )

        entry.refresh_from_db()
        assert response.status_code == 302
        assert entry.left_on is None
        assert entry.left_reason == ""
