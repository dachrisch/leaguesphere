"""R3-7: the pending transfers' player names through ``decide()``.

Moved from ``passcheck/tests`` in Phase R2 with the view it tests.
"""

from http import HTTPStatus

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from roster.tests.setup_factories.db_setup_roster import DbSetupRoster
from roster.constants import ROSTER_TRANSFER_LIST, ROSTER_TRANSFER_STATUS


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
        with self.assertNumQueries(9):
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


class TestTransferListDecisionCache(TestCase):
    """The per-team decision is made once per page, not once per transfer."""

    # query-assertion-exempt: counts decide() calls, not queries
    def test_the_decision_is_made_once_per_team(self):
        from unittest import mock

        from django.test import RequestFactory

        from core.authz import decide
        from gamedays.tests.setup_factories.factories import TeamFactory
        from roster.tests.setup_factories.factories_roster import (
            PlayerlistFactory,
            PlayerlistTransferFactory,
        )
        from roster.transfer_views import TransferListView

        giving = TeamFactory(name="Cache Giving")
        receiving = TeamFactory(name="Cache Receiving")
        for _ in range(2):
            PlayerlistTransferFactory(
                current_team=PlayerlistFactory(team=giving), new_team=receiving
            )
        request = RequestFactory().get("/")
        request.user = User.objects.create_user("cache-staff", is_staff=True)
        view = TransferListView()
        view.setup(request)
        with mock.patch("roster.transfer_views.decide", wraps=decide) as decision:
            list(view.get_queryset())
        # two transfers over the same two teams: the second transfer reuses
        # the first team's decision instead of deciding again
        assert decision.call_count == 1


class TestTransferListStatusTabs(TestCase):
    """The inbox filters by status; an unknown status falls back to pending."""

    # query-assertion-exempt: asserts the listed rows, not a query budget
    def test_the_all_tab_lists_a_decided_transfer(self):
        from roster.tests.setup_factories.factories_roster import (
            PlayerlistTransferFactory,
        )

        decided = PlayerlistTransferFactory(status="approved")
        self.client.force_login(User.objects.create_user("tabs-staff", is_staff=True))
        pin_request_path_caches()
        response = self.client.get(
            reverse(ROSTER_TRANSFER_STATUS, kwargs={"status": "all"})
        )
        pks = [transfer.pk for transfer in response.context["object_list"]]
        assert decided.pk in pks

    # query-assertion-exempt: asserts the fallback filter, not a query budget
    def test_an_unknown_status_falls_back_to_pending(self):
        from roster.tests.setup_factories.factories_roster import (
            PlayerlistTransferFactory,
        )

        pending = PlayerlistTransferFactory(status="pending")
        PlayerlistTransferFactory(status="approved")
        self.client.force_login(
            User.objects.create_user("tabs-fallback-staff", is_staff=True)
        )
        pin_request_path_caches()
        response = self.client.get(
            reverse(ROSTER_TRANSFER_STATUS, kwargs={"status": "bogus"})
        )
        pks = [transfer.pk for transfer in response.context["object_list"]]
        assert pks == [pending.pk]


class TestTransferListNotes(TestCase):
    """Notes stay staff-only on the public transfer list (review finding 2)."""

    def _hide(self):
        from gamedays.tests.setup_factories.db_setup import DBSetup
        from roster.models import PlayerlistTransfer
        from roster.tests.setup_factories.db_setup_roster import DbSetupRoster

        transfer = DbSetupRoster.create_player_transfer(1)[0]
        PlayerlistTransfer.objects.filter(pk=transfer.pk).update(
            release_note="TransferNoteRelease",
            acceptance_note="TransferNoteAccept",
            note="TransferNoteDecision",
        )
        team_user = DBSetup().create_new_user(transfer.current_team.team.name)
        return transfer, team_user

    # query-assertion-exempt: asserts visibility per role, not a budget
    def test_a_team_account_does_not_read_the_notes(self):
        _, team_user = self._hide()
        self.client.force_login(team_user)
        pin_request_path_caches()
        body = self.client.get(reverse(ROSTER_TRANSFER_LIST)).content.decode()
        assert "TransferNote" not in body

    # query-assertion-exempt: asserts visibility per role, not a budget
    def test_staff_reads_the_notes(self):
        _, team_user = self._hide()
        staff = User.objects.create_user("notes-staff", is_staff=True)
        self.client.force_login(staff)
        pin_request_path_caches()
        body = self.client.get(reverse(ROSTER_TRANSFER_LIST)).content.decode()
        assert "TransferNoteRelease" in body
        assert "TransferNoteAccept" in body
        assert "TransferNoteDecision" in body


class TestTransferListQueryCount(TestCase):
    """select_related keeps the inbox at a constant query count (finding 3)."""

    def test_the_query_count_does_not_grow_with_the_transfer_count(self):
        from roster.tests.setup_factories.db_setup_roster import DbSetupRoster

        DbSetupRoster.create_player_transfer(1)
        self.client.force_login(User.objects.create_user("count-staff", is_staff=True))
        pin_request_path_caches()
        # warm the process-wide caches first
        self.client.get(reverse(ROSTER_TRANSFER_LIST))
        with self.assertNumQueries(9):
            self.client.get(reverse(ROSTER_TRANSFER_LIST))
        DbSetupRoster.create_player_transfer(3)
        with self.assertNumQueries(9):
            self.client.get(reverse(ROSTER_TRANSFER_LIST))


class TestTransferListStatusPaths(TestCase):
    # query-assertion-exempt: asserts the tab URLs and decider display, not a budget
    def test_status_tabs_are_path_urls(self):
        self.client.force_login(User.objects.create_user("path-staff", is_staff=True))
        pin_request_path_caches()
        body = self.client.get(reverse(ROSTER_TRANSFER_LIST)).content.decode()
        for status in ("pending", "approved", "rejected", "all"):
            assert reverse(ROSTER_TRANSFER_STATUS, kwargs={"status": status}) in body
        assert "?status=" not in body

    # query-assertion-exempt: asserts the decider display and masking, not a budget
    def test_decided_transfer_shows_the_decider_and_masks_it_when_anonymous(self):
        from django.utils import timezone

        from core.serializer_utils import Obfuscator
        from roster.tests.setup_factories.factories_roster import (
            PlayerlistTransferFactory,
        )

        approver = User.objects.create_user("decider-user", is_staff=True)
        transfer = PlayerlistTransferFactory(
            status="approved",
            approval_date=timezone.now(),
            approved_by=approver,
        )
        url = reverse(ROSTER_TRANSFER_STATUS, kwargs={"status": "approved"})
        self.client.force_login(approver)
        pin_request_path_caches()
        body = self.client.get(url).content.decode()
        assert "Genehmigt von" in body
        assert "decider-user" in body
        self.client.logout()
        body = self.client.get(url).content.decode()
        assert "Genehmigt von" in body
        assert Obfuscator.obfuscate("decider-user") in body
        assert "decider-user" not in body
        assert transfer.status == "approved"

    # query-assertion-exempt: asserts the rejected wording and status badge, not a budget
    def test_a_rejected_transfer_reports_the_rejecter_without_the_gray_badge(self):
        from django.utils import timezone

        from roster.tests.setup_factories.factories_roster import (
            PlayerlistTransferFactory,
        )

        rejecter = User.objects.create_user("rejecter-user", is_staff=True)
        PlayerlistTransferFactory(
            status="rejected",
            approval_date=timezone.now(),
            approved_by=rejecter,
        )
        self.client.force_login(rejecter)
        pin_request_path_caches()
        body = self.client.get(
            reverse(ROSTER_TRANSFER_STATUS, kwargs={"status": "rejected"})
        ).content.decode()
        assert "Abgelehnt von" in body
        assert "rejecter-user" in body
        assert "badge bg-secondary" not in body
