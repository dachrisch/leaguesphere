"""The two-sided transfer workflow through the roster views (plan Phase 3).

The sending team releases, the receiving team accepts or rejects, the league
overrides. The service state machine is covered in ``test_transfer_workflow``;
this file proves the D26 permissions and the form wiring.
"""

from http import HTTPStatus

from django.test import TestCase
from django.urls import reverse

from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
)
from roster.constants import ROSTER_PLAYER_TRANSFER
from roster.models import Playerlist, PlayerlistTransfer
from roster.tests.setup_factories.factories_roster import PlayerlistFactory
from roster.service.transfer_service import TransferService


class TransferViewFixture(TestCase):
    def setUp(self):
        pin_request_path_caches()
        self.league = LeagueFactory(name="View Transfer League")
        self.season = SeasonFactory(name="2026")
        self.giving = TeamFactory(name="Giving FC", description="Giving FC")
        self.receiving = TeamFactory(name="Receiving FC", description="Receiving FC")
        self.third = TeamFactory(name="Third FC", description="Third FC")
        SeasonLeagueTeamFactory(
            season=self.season,
            league=self.league,
            teams=[self.receiving, self.third],
        )
        LeagueSeasonConfigFactory(
            league=self.league,
            season=self.season,
            staff_notification_email="liga@example.org",
        )
        # year_of_birth is a random 1900..2200 in PersonFactory; pin it so a
        # disabled form field never fails validation at random.
        self.entry = PlayerlistFactory(
            team=self.giving,
            season=self.season,
            player__person__year_of_birth=1990,
        )
        self.giving_user = DBSetup().create_new_user(self.giving.name)
        self.receiving_user = DBSetup().create_new_user(self.receiving.name)
        self.staff = DBSetup().create_new_user("view-transfer-staff", is_staff=True)
        self.outsider = DBSetup().create_new_user("view-transfer-outsider")
        self.url = reverse(ROSTER_PLAYER_TRANSFER, kwargs={"pk": self.entry.pk})

    def released(self):
        return TransferService(
            self.entry, self.receiving, user=self.giving_user
        ).initiate(confirmed=True)

    def login(self, user):
        self.client.force_login(user)
        pin_request_path_caches()


class TestRelease(TransferViewFixture):
    # query-assertion-exempt: workflow behaviour; middleware/cache TTLs make exact counts flaky and the service tests assert the budget
    def test_the_sending_manager_releases(self):
        self.login(self.giving_user)
        response = self.client.post(
            self.url,
            {
                "new_team": self.receiving.pk,
                "action_type": "pending",
                "confirm_landesverband": True,
            },
        )
        assert response.status_code == HTTPStatus.FOUND
        transfer = PlayerlistTransfer.objects.get()
        assert transfer.status == "pending"
        assert transfer.team_confirmed_at is not None
        assert transfer.initiated_by == self.giving_user

    # query-assertion-exempt: workflow behaviour; middleware/cache TTLs make exact counts flaky and the service tests assert the budget
    def test_release_without_the_confirmation_is_refused(self):
        self.login(self.giving_user)
        response = self.client.post(
            self.url,
            {"new_team": self.receiving.pk, "action_type": "pending"},
        )
        assert response.status_code == HTTPStatus.OK
        assert PlayerlistTransfer.objects.count() == 0

    # query-assertion-exempt: workflow behaviour; middleware/cache TTLs make exact counts flaky and the service tests assert the budget
    def test_a_duplicate_pending_is_refused(self):
        self.released()
        self.login(self.giving_user)
        response = self.client.post(
            self.url,
            {
                "new_team": self.receiving.pk,
                "action_type": "pending",
                "confirm_landesverband": True,
            },
        )
        assert response.status_code == HTTPStatus.OK
        assert PlayerlistTransfer.objects.count() == 1


class TestDecision(TransferViewFixture):
    # query-assertion-exempt: workflow behaviour; middleware/cache TTLs make exact counts flaky and the service tests assert the budget
    def test_the_receiving_manager_accepts_and_the_player_moves(self):
        self.released()
        self.login(self.receiving_user)
        response = self.client.post(
            self.url, {"action_type": "accept", "note": "Willkommen"}
        )
        assert response.status_code == HTTPStatus.FOUND
        transfer = PlayerlistTransfer.objects.get()
        assert transfer.status == "approved"
        assert transfer.accepted_by == self.receiving_user
        assert Playerlist.objects.filter(team=self.receiving).exists()

    # query-assertion-exempt: workflow behaviour; middleware/cache TTLs make exact counts flaky and the service tests assert the budget
    def test_an_unrelated_manager_cannot_accept(self):
        self.released()
        self.login(self.outsider)
        response = self.client.post(self.url, {"action_type": "accept"})
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert PlayerlistTransfer.objects.get().status == "pending"

    # query-assertion-exempt: workflow behaviour; middleware/cache TTLs make exact counts flaky and the service tests assert the budget
    def test_the_receiving_manager_rejects(self):
        self.released()
        self.login(self.receiving_user)
        response = self.client.post(
            self.url, {"action_type": "rejected", "note": "Passt nicht"}
        )
        assert response.status_code == HTTPStatus.FOUND
        transfer = PlayerlistTransfer.objects.get()
        assert transfer.status == "rejected"
        assert transfer.note == "Passt nicht"
        assert not Playerlist.objects.filter(team=self.receiving).exists()

    # query-assertion-exempt: workflow behaviour; middleware/cache TTLs make exact counts flaky and the service tests assert the budget
    def test_the_league_admin_overrides(self):
        self.released()
        self.login(self.staff)
        response = self.client.post(self.url, {"action_type": "league_approve"})
        assert response.status_code == HTTPStatus.FOUND
        transfer = PlayerlistTransfer.objects.get()
        assert transfer.status == "approved"
        assert transfer.accepted_by is None
        assert transfer.approved_by == self.staff
        assert Playerlist.objects.filter(team=self.receiving).exists()

    # query-assertion-exempt: asserts the recorded rejection, not a budget
    def test_the_league_admin_rejects(self):
        self.released()
        self.login(self.staff)
        response = self.client.post(
            self.url, {"action_type": "rejected", "note": "Liga sagt nein"}
        )
        assert response.status_code == HTTPStatus.FOUND
        transfer = PlayerlistTransfer.objects.get()
        assert transfer.status == "rejected"
        assert transfer.approved_by == self.staff

    # query-assertion-exempt: asserts the permission refusal, not a budget
    def test_an_unknown_action_is_refused(self):
        self.login(self.staff)
        response = self.client.post(self.url, {"action_type": "bogus"})
        assert response.status_code == HTTPStatus.FORBIDDEN

    # query-assertion-exempt: asserts the permission refusal, not a budget
    def test_a_reject_without_a_pending_transfer_is_refused(self):
        self.login(self.giving_user)
        response = self.client.post(self.url, {"action_type": "rejected"})
        assert response.status_code == HTTPStatus.FORBIDDEN

    # query-assertion-exempt: workflow behaviour; middleware/cache TTLs make exact counts flaky and the service tests assert the budget
    def test_accept_before_the_release_is_refused(self):
        PlayerlistTransfer.objects.create(
            current_team=self.entry, new_team=self.receiving
        )
        self.login(self.receiving_user)
        response = self.client.post(self.url, {"action_type": "accept"})
        assert response.status_code == HTTPStatus.OK
        assert not Playerlist.objects.filter(team=self.receiving).exists()


class TestSecondTransfer(TransferViewFixture):
    # query-assertion-exempt: workflow behaviour; middleware/cache TTLs make exact counts flaky and the service tests assert the budget
    def test_a_second_transfer_from_the_new_row_is_allowed(self):
        self.released()
        TransferService(self.entry, self.receiving, user=self.receiving_user).accept()
        moved = Playerlist.objects.get(team=self.receiving)
        self.login(self.receiving_user)
        response = self.client.post(
            reverse(ROSTER_PLAYER_TRANSFER, kwargs={"pk": moved.pk}),
            {
                "new_team": self.third.pk,
                "action_type": "pending",
                "confirm_landesverband": True,
            },
        )
        assert response.status_code == HTTPStatus.FOUND
        assert PlayerlistTransfer.objects.filter(
            current_team=moved, status="pending"
        ).exists()
