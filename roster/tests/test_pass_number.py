"""Pass-number requests, decisions and direct edits (plan Phase 9).

The service tests prove the state machine (request -> decision, direct edit),
the view tests the permission split: a team asks, the league decides.
"""

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
)
from roster.constants import (
    ROSTER_PASS_NUMBER,
    ROSTER_PASS_NUMBER_DECIDE,
    ROSTER_PASS_NUMBER_LIST,
)
from roster.models import NotificationRecord, PassNumberChangeRequest, Player
from roster.service.notification_service import NotificationService
from roster.service.pass_number_service import (
    PassNumberNotPending,
    PassNumberRequestPending,
    PassNumberService,
    PassNumberUnchanged,
)
from roster.tests.setup_factories.ban_setup import create_ban_scenario

NUMBER = "999999"


class PassNumberFixture(TestCase):
    def setUp(self):
        self.scenario = create_ban_scenario(season_name="2030", season_started=False)
        self.row = self.scenario.roster_row
        self.player = self.scenario.player
        self.team = self.scenario.source_team
        self.league = self.scenario.league
        self.season = self.scenario.season
        self.staff = User.objects.create_user("pass-staff", is_staff=True)
        self.team_user = DBSetup().create_new_user(self.team.name)
        self.outsider = User.objects.create_user("pass-outsider")
        LeagueSeasonConfigFactory(
            league=self.league,
            season=self.season,
            staff_notification_email="liga@example.org",
        )
        self.url = reverse(ROSTER_PASS_NUMBER, kwargs={"pk": self.row.pk})
        self.list_url = reverse(ROSTER_PASS_NUMBER_LIST)

    def login(self, user):
        self.client.force_login(user)
        pin_request_path_caches()
        # warm the per-process middleware caches so the exact counts below do
        # not depend on test order
        self.client.get(reverse("roster-app-view"))

    def request(self):
        return PassNumberService().request(
            self.row, NUMBER, "Tippfehler", self.team_user
        )


class TestPassNumberService(PassNumberFixture):
    def test_a_request_waits_for_the_decision(self):
        with self.assertNumQueries(9):
            request = self.request()
        assert request.status == "pending"
        assert request.requested_number == NUMBER
        assert request.requested_by == self.team_user
        self.player.refresh_from_db()
        assert self.player.pass_number != NUMBER
        entry = self.player.history.get(action="pass_number_requested")
        assert entry.changes["pass_number"]["new"] == NUMBER
        notification = NotificationRecord.objects.get(kind="pass_number_requested")
        assert notification.recipient == "liga@example.org"

    def test_an_approval_changes_the_number(self):
        request = self.request()
        with self.assertNumQueries(8):
            PassNumberService().decide(request, self.staff, True, note="geprüft")
        request.refresh_from_db()
        self.player.refresh_from_db()
        assert request.status == "approved"
        assert request.decided_by == self.staff
        assert self.player.pass_number == NUMBER
        entry = self.player.history.get(action="pass_number_approved")
        assert entry.changes["pass_number"] == {
            "old": entry.changes["pass_number"]["old"],
            "new": NUMBER,
        }

    def test_a_rejection_keeps_the_number(self):
        request = self.request()
        old = str(self.player.pass_number)
        with self.assertNumQueries(7):
            PassNumberService().decide(request, self.staff, False, note="nein")
        request.refresh_from_db()
        self.player.refresh_from_db()
        assert request.status == "rejected"
        assert self.player.pass_number == old
        assert self.player.history.filter(action="pass_number_rejected").count() == 1

    def test_a_second_pending_request_is_refused(self):
        self.request()
        with self.assertNumQueries(5):
            with self.assertRaises(PassNumberRequestPending):
                self.request()

    def test_the_same_number_is_refused(self):
        with self.assertNumQueries(4):
            with self.assertRaises(PassNumberUnchanged):
                PassNumberService().request(
                    self.row, self.player.pass_number, "x", self.team_user
                )

    def test_a_decided_request_cannot_be_decided_again(self):
        request = self.request()
        PassNumberService().decide(request, self.staff, True)
        with self.assertNumQueries(4):
            with self.assertRaises(PassNumberNotPending):
                PassNumberService().decide(request, self.staff, False)

    def test_the_direct_edit_bypasses_the_request(self):
        with self.assertNumQueries(5):
            PassNumberService().direct_edit(
                self.row, NUMBER, self.staff, note="Korrektur"
            )
        self.player.refresh_from_db()
        assert self.player.pass_number == NUMBER
        assert PassNumberChangeRequest.objects.count() == 0
        assert self.player.history.filter(action="updated").exists()

    def test_the_direct_edit_refuses_the_same_number(self):
        with self.assertNumQueries(4):
            with self.assertRaises(PassNumberUnchanged):
                PassNumberService().direct_edit(
                    self.row, self.player.pass_number, self.staff
                )

    def test_without_an_address_the_notification_is_kept_as_no_recipient(self):
        NotificationRecord.objects.all().delete()
        from league_table.models import LeagueSeasonConfig

        LeagueSeasonConfig.objects.update(staff_notification_email="")
        with self.assertNumQueries(9):
            self.request()
        notification = NotificationRecord.objects.get(kind="pass_number_requested")
        assert notification.recipient == ""
        assert notification.status == "no_recipient"


class TestPassNumberViews(PassNumberFixture):
    def test_the_team_requests_from_the_player_page(self):
        self.login(self.team_user)
        with self.assertNumQueries(19):
            response = self.client.post(
                self.url, {"new_number": NUMBER, "note": "Tippfehler"}
            )
        assert response.status_code == 302
        assert PassNumberChangeRequest.objects.get().status == "pending"

    def test_an_incomplete_request_is_shown_again(self):
        self.login(self.team_user)
        with self.assertNumQueries(15):
            response = self.client.post(self.url, {"new_number": NUMBER})
        assert response.status_code == 200
        assert not PassNumberChangeRequest.objects.exists()

    def test_the_league_admin_edits_directly(self):
        self.login(self.staff)
        with self.assertNumQueries(13):
            response = self.client.post(self.url, {"new_number": NUMBER, "note": ""})
        assert response.status_code == 302
        self.player.refresh_from_db()
        assert self.player.pass_number == NUMBER
        assert PassNumberChangeRequest.objects.count() == 0

    def test_an_outsider_cannot_open_the_page(self):
        self.login(self.outsider)
        with self.assertNumQueries(6):
            response = self.client.get(self.url)
        assert response.status_code == 403

    def test_a_team_account_may_not_decide(self):
        request = self.request()
        self.login(self.team_user)
        with self.assertNumQueries(7):
            response = self.client.get(
                reverse(ROSTER_PASS_NUMBER_DECIDE, kwargs={"pk": request.pk})
            )
        assert response.status_code == 403

    def test_the_inbox_lists_the_request(self):
        request = self.request()
        self.login(self.staff)
        self.client.get(self.list_url)  # warm the per-process caches
        with self.assertNumQueries(8):
            response = self.client.get(self.list_url)
        body = response.content.decode()
        assert response.status_code == 200
        assert self.player.person.last_name in body
        assert NUMBER in body
        assert reverse(ROSTER_PASS_NUMBER_DECIDE, kwargs={"pk": request.pk}) in body

    def test_the_inbox_all_tab_lists_every_status(self):
        request = self.request()
        PassNumberService().decide(request, self.staff, True)
        self.login(self.staff)
        url = self.list_url + "?status=all"
        self.client.get(url)  # warm the per-process caches
        with self.assertNumQueries(6):
            response = self.client.get(url)
        assert response.status_code == 200
        assert len(response.context["object_list"]) == 1

    def test_the_inbox_reads_a_team_once_for_two_requests(self):
        from roster.tests.setup_factories.factories_roster import (
            PlayerlistFactory,
        )

        second_row = PlayerlistFactory(team=self.team, season=self.season)
        self.request()
        PassNumberService().request(second_row, NUMBER, "Zweiter", self.team_user)
        self.login(self.staff)
        self.client.get(self.list_url)  # warm the per-process caches
        with self.assertNumQueries(9):
            response = self.client.get(self.list_url)
        assert response.status_code == 200
        assert len(response.context["object_list"]) == 2

    def test_a_request_without_a_roster_row_is_readable(self):
        request = self.request()
        self.row.delete()
        self.login(self.staff)
        with self.assertNumQueries(9):
            response = self.client.get(
                reverse(ROSTER_PASS_NUMBER_DECIDE, kwargs={"pk": request.pk})
            )
        assert response.status_code == 200

    def test_a_second_decision_reports_the_error(self):
        request = self.request()
        PassNumberService().decide(request, self.staff, True)
        self.login(self.staff)
        decide_url = reverse(ROSTER_PASS_NUMBER_DECIDE, kwargs={"pk": request.pk})
        with self.assertNumQueries(14):
            response = self.client.post(
                decide_url, {"decision": "reject", "note": "nochmal"}
            )
        assert response.status_code == 302
        request.refresh_from_db()
        assert request.status == "approved"

    def test_a_decision_without_a_choice_is_shown_again(self):
        request = self.request()
        self.login(self.staff)
        decide_url = reverse(ROSTER_PASS_NUMBER_DECIDE, kwargs={"pk": request.pk})
        with self.assertNumQueries(11):
            response = self.client.post(decide_url, {"note": "ohne Auswahl"})
        assert response.status_code == 200
        request.refresh_from_db()
        assert request.status == "pending"

    def test_the_decision_page_approves(self):
        request = self.request()
        self.login(self.staff)
        decide_url = reverse(ROSTER_PASS_NUMBER_DECIDE, kwargs={"pk": request.pk})
        self.client.get(decide_url)  # warm the per-process caches
        with self.assertNumQueries(18):
            response = self.client.post(
                decide_url, {"decision": "approve", "note": "geprüft"}
            )
        assert response.status_code == 302
        self.player.refresh_from_db()
        assert self.player.pass_number == NUMBER


class TestRecipientForSeason(SimpleTestCase):
    def test_without_a_season_there_is_no_recipient(self):
        assert NotificationService.recipient_for_season(team_id=1, season_id=None) == ""
