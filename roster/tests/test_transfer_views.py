"""The two-sided transfer workflow through the roster views (plan Phase 3).

The sending team releases, the receiving team accepts or rejects, the league
overrides. The service state machine is covered in ``test_transfer_workflow``;
this file proves the D26 permissions and the form wiring.
"""

from http import HTTPStatus

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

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
from roster.constants import (
    ROSTER_PLAYER_TRANSFER,
    ROSTER_TRANSFER_LIST,
    ROSTER_TRANSFER_STATUS,
)
from roster.models import Playerlist, PlayerlistTransfer
from roster.tests.setup_factories.factories_roster import (
    PlayerlistFactory,
    PlayerlistTransferFactory,
)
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

    # query-assertion-exempt: renders the flash wording after the redirect
    def test_the_release_flash_says_initialized(self):
        self.login(self.giving_user)
        response = self.client.post(
            self.url,
            {
                "new_team": self.receiving.pk,
                "action_type": "pending",
                "confirm_landesverband": True,
            },
            follow=True,
        )
        body = response.content.decode()
        assert "für Transfer initialisiert" in body
        assert "für Transfer freigegeben" not in body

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
    # query-assertion-exempt: asserts the permission refusal, not a budget
    def test_the_receiving_manager_can_no_longer_accept(self):
        # Owner decision 2026-12-16: only the Liga completes a transfer.
        self.released()
        self.login(self.receiving_user)
        response = self.client.post(
            self.url, {"action_type": "accept", "note": "Willkommen"}
        )
        assert response.status_code == HTTPStatus.FORBIDDEN
        transfer = PlayerlistTransfer.objects.get()
        assert transfer.status == "pending"
        assert transfer.accepted_by is None
        assert not Playerlist.objects.filter(team=self.receiving).exists()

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


class TestSecondTransfer(TransferViewFixture):
    # query-assertion-exempt: workflow behaviour; middleware/cache TTLs make exact counts flaky and the service tests assert the budget
    def test_a_second_transfer_from_the_new_row_is_allowed(self):
        self.released()
        TransferService(self.entry, self.receiving, user=self.staff).league_approve()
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


class TestTransferFormRendering(TransferViewFixture):
    """The decision block must actually render (review finding 1).

    The old view tests POSTed the URL directly, so a template gate on a context
    key the view no longer sets went unnoticed.
    """

    def get(self, user):
        self.login(user)
        return self.client.get(self.url)

    # query-assertion-exempt: renders per role, asserted by the buttons
    def test_the_sending_manager_sees_the_initialization(self):
        body = self.get(self.giving_user).content.decode()
        assert "Transfer initialisieren" in body
        assert "Transfer freigeben" not in body
        assert "Annehmen" not in body

    # query-assertion-exempt: renders per role, asserted by the buttons
    def test_the_receiving_manager_sees_only_the_reject(self):
        # Owner decision 2026-12-16: the receiving manager no longer accepts;
        # rejecting stays theirs.
        self.released()
        body = self.get(self.receiving_user).content.decode()
        assert "Annehmen" not in body
        assert "Genehmigen" not in body
        assert "Ablehnen" in body

    # query-assertion-exempt: renders per role, asserted by the buttons
    def test_the_sending_manager_sees_the_released_state_without_accept(self):
        self.released()
        body = self.get(self.giving_user).content.decode()
        assert "initialisiert am" in body
        assert "Annehmen" not in body
        assert "Ablehnen" in body

    # query-assertion-exempt: renders per role, asserted by the banner wording
    def test_the_unreleased_banner_says_not_initialized(self):
        PlayerlistTransferFactory(
            current_team=self.entry, new_team=self.receiving, season=self.season
        )
        body = self.get(self.giving_user).content.decode()
        assert "noch nicht vom abgebenden Team initialisiert" in body
        assert "noch nicht vom abgebenden Team freigegeben" not in body

    # query-assertion-exempt: renders per role, asserted by the note label
    def test_the_release_note_is_labelled_as_initialization(self):
        transfer = self.released()
        PlayerlistTransfer.objects.filter(pk=transfer.pk).update(
            release_note="Kader geprüft"
        )
        body = self.get(self.giving_user).content.decode()
        assert "Initialisierungs-Notiz: Kader geprüft" in body
        assert "Freigabe-Notiz" not in body

    # query-assertion-exempt: renders per role, asserted by the buttons
    def test_the_league_admin_sees_the_league_decision(self):
        self.released()
        body = self.get(self.staff).content.decode()
        assert "Genehmigen" in body
        assert "Genehmigen (Liga)" not in body

    # query-assertion-exempt: asserts the refusal, not a budget
    def test_an_outsider_sees_no_decision_actions(self):
        self.released()
        response = self.get(self.outsider)
        assert response.status_code == HTTPStatus.FORBIDDEN


class TestLeagueDecisionUnderRbac(TransferViewFixture):
    """The league grant needs the real league, not ``None`` (finding 5)."""

    # query-assertion-exempt: asserts the RBAC-ON decision, not a budget
    def test_a_league_admin_may_override_with_rbac_on(self):
        from access.service.rollout import set_rollout
        from access.tests.world import World
        from core.authz import ON

        world = World()
        entry = PlayerlistFactory(
            team=world.x,
            season=world.season,
            player__person__year_of_birth=1990,
        )
        PlayerlistTransfer.objects.create(
            current_team=entry,
            new_team=world.y,
            season=world.season,
            team_confirmed_at=timezone.now(),
        )
        league_admin = world.user_with(
            "rbac-league-admin", preset="LEAGUE_ADMIN", league=world.a
        ).user
        set_rollout(league="all", area="rosters", mode=ON)
        # the regression itself: with league=None the grant cannot match
        from django.test import RequestFactory

        from roster.service.roster_authz import transfer_league_allowed

        request = RequestFactory().get("/")
        request.user = league_admin
        assert transfer_league_allowed(request, None) is False
        assert transfer_league_allowed(request, world.a) is True
        self.client.force_login(league_admin)
        pin_request_path_caches()
        response = self.client.post(
            reverse(ROSTER_PLAYER_TRANSFER, kwargs={"pk": entry.pk}),
            {"action_type": "league_approve"},
        )
        assert response.status_code == HTTPStatus.FOUND
        assert PlayerlistTransfer.objects.get(current_team=entry).status == "approved"


class TestTransferListWording(TestCase):
    """The release stamp is the initialization time, not an approval badge."""

    # query-assertion-exempt: renders the wording, not a query budget
    def test_the_stamp_is_plain_initialized_text(self):
        PlayerlistTransferFactory(team_confirmed_at=timezone.now(), status="pending")
        self.client.force_login(
            User.objects.create_user("wording-staff", is_staff=True)
        )
        pin_request_path_caches()
        body = self.client.get(reverse(ROSTER_TRANSFER_LIST)).content.decode()
        assert "Initialisiert am" in body
        assert "Freigegeben" not in body
        assert "badge bg-info" not in body

    # query-assertion-exempt: renders the wording, not a query budget
    def test_the_release_note_is_labelled_as_initialization_on_the_list(self):
        PlayerlistTransferFactory(
            team_confirmed_at=timezone.now(),
            status="pending",
            release_note="Kader geprüft",
        )
        self.client.force_login(
            User.objects.create_user("wording-list-staff", is_staff=True)
        )
        pin_request_path_caches()
        body = self.client.get(reverse(ROSTER_TRANSFER_LIST)).content.decode()
        assert "Initialisierungs-Notiz: Kader geprüft" in body
        assert "Freigabe-Notiz" not in body

    # query-assertion-exempt: renders the wording, not a query budget
    def test_the_approved_stamp_and_note_use_genehmigt(self):
        PlayerlistTransferFactory(
            status="approved",
            approval_date=timezone.now(),
            acceptance_note="Liga war einverstanden",
        )
        self.client.force_login(
            User.objects.create_user("wording-approver", is_staff=True)
        )
        pin_request_path_caches()
        body = self.client.get(
            reverse(ROSTER_TRANSFER_STATUS, kwargs={"status": "approved"})
        ).content.decode()
        assert "Genehmigt" in body
        assert "Genehmigungs-Notiz: Liga war einverstanden" in body
        assert "Angenommen" not in body
        assert "Annahme-Notiz" not in body
