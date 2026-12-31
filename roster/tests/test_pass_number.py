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
    ROSTER_PASS_NUMBER_STATUS,
)
from notifications.models import EmailDelivery, Notification
from notifications.rendering import render
from roster.models import PassNumberChangeRequest, Player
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
        with self.assertNumQueries(14):
            request = self.request()
        assert request.status == "pending"
        assert request.requested_number == NUMBER
        assert request.requested_by == self.team_user
        self.player.refresh_from_db()
        assert self.player.pass_number != NUMBER
        entry = self.player.history.get(action="pass_number_requested")
        assert entry.changes["pass_number"]["new"] == NUMBER
        notification = Notification.objects.get(kind="roster.change_requested")
        assert notification.user_id == self.staff.pk
        assert notification.subject == f"passnumberchangerequest:{request.pk}"
        delivery = EmailDelivery.objects.get(kind="roster.change_requested")
        assert delivery.recipient_email == "liga@example.org"

    def test_an_approval_changes_the_number(self):
        request = self.request()
        with self.assertNumQueries(14):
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
        with self.assertNumQueries(13):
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

    # query-assertion-exempt: asserts the team notification, not a budget
    def test_a_decision_notifies_the_team_account(self):
        self.team_user.email = "team@example.org"
        self.team_user.save(update_fields=["email"])
        request = self.request()
        PassNumberService().decide(request, self.staff, True, note="ok")
        notification = Notification.objects.get(
            kind="roster.change_approved", user=self.team_user
        )
        delivery = EmailDelivery.objects.get(
            kind="roster.change_approved", notification=notification
        )
        assert delivery.recipient_email == "team@example.org"
        assert delivery.status == EmailDelivery.RECORDED
        assert "genehmigt" in render(notification.kind, notification.params).title

    # query-assertion-exempt: asserts decider display/masking, not a budget
    def test_the_inbox_shows_the_decider_and_masks_it_when_anonymous(self):
        request = self.request()
        PassNumberService().decide(request, self.staff, True, note="ok")
        url = reverse(ROSTER_PASS_NUMBER_STATUS, kwargs={"status": "all"})
        self.login(self.staff)
        body = self.client.get(url).content.decode()
        assert "Entschieden von" in body
        assert "pass-staff" in body
        self.client.logout()
        body = self.client.get(url).content.decode()
        assert "***" in body
        assert "pass-staff" not in body

    # query-assertion-exempt: asserts the tab URLs, not a budget
    def test_the_inbox_tabs_are_path_urls(self):
        self.login(self.staff)
        body = self.client.get(self.list_url).content.decode()
        for status in ("pending", "approved", "rejected", "all"):
            assert reverse(ROSTER_PASS_NUMBER_STATUS, kwargs={"status": status}) in body
        assert "?status=" not in body

    # query-assertion-exempt: asserts the jersey request state machine, not a budget
    def test_a_jersey_request_changes_only_after_approval(self):
        request = PassNumberService().request_change(
            self.row,
            jersey_number=77,
            note="Trikot neu",
            actor=self.team_user,
        )
        assert request.requested_jersey_number == 77
        assert request.requested_number == ""
        assert "Trikotnummer 77" in str(request)
        self.row.refresh_from_db()
        assert self.row.jersey_number != 77
        assert self.player.history.filter(action="jersey_number_requested").count() == 1
        assert Notification.objects.filter(kind="roster.change_requested").exists()
        PassNumberService().decide(request, self.staff, True, note="ok")
        self.row.refresh_from_db()
        assert self.row.jersey_number == 77
        assert self.player.history.filter(action="jersey_number_approved").count() == 1
        assert Notification.objects.filter(kind="roster.change_approved").exists()

    # query-assertion-exempt: asserts the jersey rejection keeps the number, not a budget
    def test_a_jersey_rejection_keeps_the_number(self):
        request = PassNumberService().request_change(
            self.row,
            jersey_number=77,
            note="Trikot neu",
            actor=self.team_user,
        )
        PassNumberService().decide(request, self.staff, False, note="nein")
        self.row.refresh_from_db()
        assert self.row.jersey_number != 77
        assert self.player.history.filter(action="jersey_number_rejected").count() == 1

    # query-assertion-exempt: asserts the marker request state machine, not a budget
    def test_a_marker_request_changes_only_after_approval(self):
        request = PassNumberService().request_change(
            self.row,
            foreigner_marker=True,
            has_youth_pass=True,
            note="Pass geprüft",
            actor=self.team_user,
        )
        assert request.requested_number == ""
        assert request.requested_foreigner_marker is True
        assert request.requested_has_youth_pass is True
        self.player.refresh_from_db()
        assert self.player.foreigner_marker is False
        assert self.player.has_youth_pass is False
        assert self.player.history.filter(action="markers_requested").count() == 1
        assert Notification.objects.filter(kind="roster.change_requested").exists()

        PassNumberService().decide(request, self.staff, True, note="ok")
        request.refresh_from_db()
        self.player.refresh_from_db()
        assert request.status == "approved"
        assert self.player.foreigner_marker is True
        assert self.player.has_youth_pass is True
        assert self.player.history.filter(action="markers_approved").count() == 1
        assert Notification.objects.filter(kind="roster.change_approved").exists()

    # query-assertion-exempt: asserts the marker rejection keeps values, not a budget
    def test_a_marker_rejection_keeps_the_values(self):
        request = PassNumberService().request_change(
            self.row,
            foreigner_marker=True,
            note="Pass geprüft",
            actor=self.team_user,
        )
        PassNumberService().decide(request, self.staff, False, note="nein")
        self.player.refresh_from_db()
        assert self.player.foreigner_marker is False
        assert self.player.history.filter(action="markers_rejected").count() == 1

    # query-assertion-exempt: asserts the request state machine, not a budget
    def test_an_unchanged_marker_request_is_refused(self):
        from roster.service.pass_number_service import PlayerChangeUnchanged

        with self.assertRaises(PlayerChangeUnchanged):
            PassNumberService().request_change(
                self.row,
                number=self.player.pass_number,
                foreigner_marker=False,
                actor=self.team_user,
            )

    # query-assertion-exempt: asserts an empty request renders harmless text, not a budget
    def test_the_request_str_lists_number_and_markers(self):
        cases = [
            {"requested_number": "123"},
            {"requested_jersey_number": 77},
            {"requested_foreigner_marker": True},
            {"requested_has_youth_pass": False},
            {
                "requested_number": "123",
                "requested_foreigner_marker": True,
                "requested_has_youth_pass": True,
            },
            {},
        ]
        for fields in cases:
            request = PassNumberChangeRequest(player=self.player, **fields)
            text = str(request)
            assert "(" in text
            if fields.get("requested_number"):
                assert "Passnummer" in text
            if fields.get("requested_jersey_number") is not None:
                assert "Trikotnummer" in text
            if fields.get("requested_foreigner_marker") is not None:
                assert "A " in text
            if fields.get("requested_has_youth_pass") is not None:
                assert "J " in text

    # query-assertion-exempt: asserts a malformed empty request is harmless, not a budget
    def test_an_empty_request_can_be_approved_harmlessly(self):
        from roster.service.notification_service import NotificationService

        request = PassNumberChangeRequest.objects.create(player=self.player)
        created = NotificationService.player_change_requested(request, self.row)
        assert created and created[0].kind == "roster.change_requested"
        PassNumberService().decide(request, self.staff, True, note="leer")
        request.refresh_from_db()
        assert request.status == "approved"
        self.player.refresh_from_db()
        assert self.player.history.filter(action="pass_number_approved").count() == 0

    # query-assertion-exempt: asserts a player without roster rows still decides, not a budget
    def test_a_decision_without_a_roster_row_still_notifies_safely(self):
        request = self.request()
        self.row.delete()
        PassNumberService().decide(request, self.staff, True, note="ok")
        request.refresh_from_db()
        assert request.status == "approved"
        assert not Notification.objects.filter(kind="roster.change_approved").exists()
        assert not EmailDelivery.objects.filter(kind="roster.change_approved").exists()

    def test_without_an_address_the_notification_is_kept_as_no_recipient(self):
        from league_table.models import LeagueSeasonConfig

        LeagueSeasonConfig.objects.update(staff_notification_email="")
        with self.assertNumQueries(13):
            self.request()
        assert Notification.objects.filter(kind="roster.change_requested").exists()
        assert not EmailDelivery.objects.filter(kind="roster.change_requested").exists()


class TestPassNumberViews(PassNumberFixture):
    # query-assertion-exempt: asserts the inbox path and heading, not a budget
    def test_the_inbox_lives_at_the_player_change_request_path(self):
        assert self.list_url == "/roster/player-change-request/list/"
        self.login(self.staff)
        response = self.client.get(self.list_url)
        assert response.status_code == 200
        assert "Spieleränderung-Anträge" in response.content.decode()
        english = self.client.get(self.list_url, HTTP_ACCEPT_LANGUAGE="en")
        body = english.content.decode()
        assert "Player change requests" in body
        assert "Requested by" in body
        assert "Spieleränderung-Anträge" not in body

    def test_the_team_requests_from_the_player_page(self):
        self.login(self.team_user)
        with self.assertNumQueries(21):
            response = self.client.post(
                self.url, {"new_number": NUMBER, "note": "Tippfehler"}
            )
        assert response.status_code == 302
        assert PassNumberChangeRequest.objects.get().status == "pending"

    # query-assertion-exempt: asserts the marker request path, not a budget
    def test_the_team_can_request_marker_changes_from_the_pass_number_page(self):
        self.login(self.team_user)
        response = self.client.post(
            self.url,
            {
                "foreigner_marker": "on",
                "has_youth_pass": "on",
                "note": "Pass geprüft",
            },
        )
        assert response.status_code == 302
        request = PassNumberChangeRequest.objects.get()
        assert request.requested_number == ""
        assert request.requested_foreigner_marker is True
        assert request.requested_has_youth_pass is True
        self.player.refresh_from_db()
        assert self.player.foreigner_marker is False
        assert self.player.has_youth_pass is False

    # query-assertion-exempt: asserts the form fields and initial markers, not a budget
    # query-assertion-exempt: asserts the decision table contents, not a budget
    def test_the_decision_page_shows_each_change_with_prior_and_new(self):
        from roster.constants import ROSTER_PASS_NUMBER_DECIDE

        self.player.foreigner_marker = False
        self.player.has_youth_pass = True
        self.player.save(update_fields=["foreigner_marker", "has_youth_pass"])
        request = PassNumberService().request_change(
            self.row,
            number="654321",
            jersey_number=44,
            foreigner_marker=True,
            has_youth_pass=False,
            note="Alles neu",
            actor=self.team_user,
        )
        self.login(self.staff)
        response = self.client.get(
            reverse(ROSTER_PASS_NUMBER_DECIDE, kwargs={"pk": request.pk})
        )
        body = response.content.decode()
        assert response.status_code == 200
        assert "Änderung" in body
        assert "Bisher" in body
        assert "Beantragt" in body
        for needle in (
            "Passnummer",
            "654321",
            "Trikotnummer",
            "44",
            "A – Ausländerkennzeichnung",
            "J – Jugendpass",
            "Ja",
            "Nein",
        ):
            assert needle in body

    # query-assertion-exempt: asserts the button classes/markup, not a budget
    def test_the_request_page_puts_save_and_cancel_on_one_row(self):
        self.login(self.team_user)
        body = self.client.get(self.url).content.decode()
        assert '<button class="btn btn-success flex-grow-1"' in body
        assert '<a class="btn btn-outline-danger"' in body
        assert "btn-outline-danger w-100 mt-2" not in body

    # query-assertion-exempt: asserts the marker form rendering, not a budget
    def test_the_page_shows_the_marker_checkboxes_and_current_values(self):
        self.player.foreigner_marker = True
        self.player.save(update_fields=["foreigner_marker"])
        self.login(self.team_user)
        response = self.client.get(self.url)
        assert response.status_code == 200
        form = response.context["form"]
        assert form.initial["foreigner_marker"] is True
        assert form.initial["has_youth_pass"] is False
        body = response.content.decode()
        assert 'name="foreigner_marker"' in body
        assert 'name="has_youth_pass"' in body

    # query-assertion-exempt: asserts the empty-request validation error, not a budget
    def test_an_empty_marker_and_number_request_is_shown_again(self):
        self.login(self.team_user)
        response = self.client.post(self.url, {"note": "nur Notiz"})
        assert response.status_code == 200
        assert (
            "Bitte eine neue Passnummer eingeben oder eine Kennzeichnung"
            in response.content.decode()
        )
        assert not PassNumberChangeRequest.objects.exists()

    # query-assertion-exempt: asserts the admin marker-only direct edit, not a budget
    def test_the_league_admin_edits_markers_directly_without_a_new_number(self):
        old_number = str(self.player.pass_number)
        self.login(self.staff)
        page = self.client.get(self.url)
        assert page.status_code == 200
        assert str(page.context["form"].initial["new_number"]) == old_number
        response = self.client.post(
            self.url,
            {"foreigner_marker": "on", "has_youth_pass": "on", "note": ""},
        )
        assert response.status_code == 302
        self.player.refresh_from_db()
        assert self.player.foreigner_marker is True
        assert self.player.has_youth_pass is True
        assert self.player.pass_number == old_number
        assert PassNumberChangeRequest.objects.count() == 0
        entry = self.player.history.get(action="updated")
        assert entry.changes["foreigner_marker"] == {"old": False, "new": True}
        assert entry.changes["has_youth_pass"] == {"old": False, "new": True}

    def test_an_incomplete_request_is_shown_again(self):
        self.login(self.team_user)
        with self.assertNumQueries(10):
            response = self.client.post(self.url, {"new_number": NUMBER})
        assert response.status_code == 200
        assert not PassNumberChangeRequest.objects.exists()

    def test_the_league_admin_edits_directly(self):
        self.login(self.staff)
        with self.assertNumQueries(11):
            response = self.client.post(self.url, {"new_number": NUMBER, "note": ""})
        assert response.status_code == 302
        self.player.refresh_from_db()
        assert self.player.pass_number == NUMBER
        assert PassNumberChangeRequest.objects.count() == 0

    def test_an_outsider_cannot_open_the_page(self):
        self.login(self.outsider)
        with self.assertNumQueries(7):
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

    # query-assertion-exempt: masking outcome; the inbox query budget is pinned in test_the_inbox_lists_the_request
    def test_the_inbox_masks_rows_for_a_signed_in_outsider(self):
        from access.service.rollout import set_rollout
        from core.authz import ON
        from core.serializer_utils import Obfuscator

        set_rollout(league="all", area="rosters", mode=ON)
        request = self.request()
        person = self.player.person
        self.login(self.outsider)

        response = self.client.get(self.list_url)
        body = response.content.decode()

        assert response.status_code == 200
        assert f"{person.first_name} {person.last_name}" not in body
        assert (
            f"{Obfuscator.obfuscate(person.first_name)} "
            f"{Obfuscator.obfuscate(person.last_name)}"
        ) in body
        assert str(self.player.pass_number) not in body
        assert NUMBER not in body
        assert Obfuscator.obfuscate(str(self.player.pass_number)) in body
        assert Obfuscator.obfuscate(NUMBER) in body
        assert reverse(ROSTER_PASS_NUMBER_DECIDE, kwargs={"pk": request.pk}) not in body

    # query-assertion-exempt: masking outcome; the inbox query budget is pinned in test_the_inbox_lists_the_request
    def test_the_inbox_masks_the_decider_for_a_signed_in_outsider(self):
        from access.service.rollout import set_rollout
        from core.authz import ON
        from core.serializer_utils import Obfuscator

        set_rollout(league="all", area="rosters", mode=ON)
        self.request()
        PassNumberService().decide(
            PassNumberChangeRequest.objects.get(), self.staff, True
        )
        self.login(self.outsider)

        body = self.client.get(
            reverse(ROSTER_PASS_NUMBER_STATUS, kwargs={"status": "all"})
        ).content.decode()

        assert "pass-staff" not in body
        assert Obfuscator.obfuscate("pass-staff") in body

    # query-assertion-exempt: masking outcome; the inbox query budget is pinned in test_the_inbox_lists_the_request
    def test_the_inbox_unmasks_the_league_admins_rows_and_offers_decide(self):
        from access.models import SYSTEM, Grant
        from access.service.rollout import set_rollout
        from core.authz import ON

        set_rollout(league="all", area="rosters", mode=ON)
        request = self.request()
        league_admin = User.objects.create_user("pass-league-admin")
        Grant.objects.grant(
            league_admin, preset="LEAGUE_ADMIN", league=self.league, by=SYSTEM
        )
        self.login(league_admin)

        response = self.client.get(self.list_url)
        body = response.content.decode()

        assert response.status_code == 200
        assert self.player.person.first_name in body
        assert str(self.player.pass_number) in body
        assert NUMBER in body
        assert reverse(ROSTER_PASS_NUMBER_DECIDE, kwargs={"pk": request.pk}) in body

    # query-assertion-exempt: masking outcome; the inbox query budget is pinned in test_the_inbox_lists_the_request
    def test_the_inbox_unmasks_a_team_managers_rows_without_decide(self):
        from access.models import SYSTEM, Grant
        from access.service.rollout import set_rollout
        from core.authz import ON

        set_rollout(league="all", area="rosters", mode=ON)
        request = self.request()
        team_manager = User.objects.create_user("pass-team-manager")
        Grant.objects.grant(
            team_manager, preset="TEAM_MANAGER", team=self.team, by=SYSTEM
        )
        self.login(team_manager)

        response = self.client.get(self.list_url)
        body = response.content.decode()

        assert response.status_code == 200
        assert self.player.person.first_name in body
        assert NUMBER in body
        assert reverse(ROSTER_PASS_NUMBER_DECIDE, kwargs={"pk": request.pk}) not in body

    # query-assertion-exempt: masking outcome; the inbox query budget is pinned in test_the_inbox_lists_the_request
    def test_the_inbox_masks_anonymous_rows(self):
        from core.serializer_utils import Obfuscator

        self.request()
        self.client.logout()

        body = self.client.get(self.list_url).content.decode()

        assert self.player.person.first_name not in body
        assert Obfuscator.obfuscate(self.player.person.first_name) in body
        assert NUMBER not in body
        assert "***" in body

    def test_the_inbox_all_tab_lists_every_status(self):
        request = self.request()
        PassNumberService().decide(request, self.staff, True)
        self.login(self.staff)
        url = reverse(ROSTER_PASS_NUMBER_STATUS, kwargs={"status": "all"})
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
        with self.assertNumQueries(24):
            response = self.client.post(
                decide_url, {"decision": "approve", "note": "geprüft"}
            )
        assert response.status_code == 302
        self.player.refresh_from_db()
        assert self.player.pass_number == NUMBER


class TestRecipientForSeason(SimpleTestCase):
    # query-assertion-exempt: pure lookup helper, no database
    def test_without_a_season_there_is_no_recipient(self):
        assert NotificationService.recipient_for_season(team_id=1, season_id=None) == ""


class TestTeamRecipient(TestCase):
    # query-assertion-exempt: asserts the recipient lookup, not a budget
    def test_team_recipient_resolves_team_name_and_missing_team(self):
        from gamedays.tests.setup_factories.factories import TeamFactory

        team = TeamFactory(name="Recipient Team")
        assert NotificationService.team_recipient(team.pk) == ""
        assert NotificationService.team_recipient(999999) == ""
        account = User.objects.create_user(username=team.name, email="team@example.org")
        assert (
            NotificationService.team_recipient(team.pk, team_name=team.name)
            == "team@example.org"
        )
        assert (
            NotificationService._team_account(team.pk, team_name=team.name) == account
        )
        assert NotificationService._team_account(999999) is None
