"""Spielberichtsbogen markers A / J on the player form (Phase 11, #3035)."""

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON
from gamedays.models import Person
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from roster.constants import ROSTER_PLAYER_CREATE, ROSTER_PLAYER_UPDATE
from roster.models import PassNumberChangeRequest, Player, PlayerHistoryEntry
from roster.tests.setup_factories.factories_roster import PlayerlistFactory


class PlayerMarkerFormFixture(TestCase):
    def setUp(self):
        pin_request_path_caches()
        self.team = DBSetup().create_teams("MarkerTeam", 1)[0]
        self.row = PlayerlistFactory(
            team=self.team,
            jersey_number=7,
            player__pass_number="12345",
            player__person__first_name="Ada",
            player__person__last_name="Lovelace",
            player__person__year_of_birth=1990,
            player__person__sex=Person.FEMALE,
        )
        self.url = reverse(ROSTER_PLAYER_UPDATE, kwargs={"pk": self.row.pk})
        self.staff = DBSetup().create_new_user("marker-staff", is_staff=True)

    def data(self, **overrides):
        payload = {
            "team": self.team.pk,
            "jersey_number": 7,
            "first_name": "Ada",
            "last_name": "Lovelace",
            "year_of_birth": 1990,
            "sex": Person.FEMALE,
            "pass_number": "12345",
            "sideline_role": "",
        }
        payload.update(overrides)
        return payload


class TestPlayerMarkerForm(PlayerMarkerFormFixture):
    # query-assertion-exempt: asserts the saved flags and history, not a budget
    def test_staff_sets_both_markers_and_history_records_them(self):
        self.client.force_login(self.staff)

        response = self.client.post(
            self.url,
            self.data(jersey_number=11, foreigner_marker="on", has_youth_pass="on"),
        )

        assert response.status_code == 302
        self.row.refresh_from_db()
        assert self.row.jersey_number == 11
        self.row.player.refresh_from_db()
        assert self.row.player.foreigner_marker is True
        assert self.row.player.has_youth_pass is True
        entry = PlayerHistoryEntry.objects.get(action="updated")
        assert entry.changes["foreigner_marker"] == {"old": False, "new": True}
        assert entry.changes["has_youth_pass"] == {"old": False, "new": True}

    # query-assertion-exempt: asserts the request and unchanged player, not a budget
    def test_team_manager_requests_marker_changes_from_the_player_form(self):
        team_user = DBSetup().create_new_user(self.team.name, is_staff=False)
        self.client.force_login(team_user)

        page = self.client.get(self.url)
        assert page.status_code == 200
        form = page.context["form"]
        assert form.fields["foreigner_marker"].disabled is False
        assert form.fields["has_youth_pass"].disabled is False

        response = self.client.post(
            self.url,
            self.data(
                foreigner_marker="on",
                has_youth_pass="on",
                change_note="Laut Pass",
            ),
        )

        assert response.status_code == 302
        self.row.player.refresh_from_db()
        assert self.row.player.foreigner_marker is False
        assert self.row.player.has_youth_pass is False
        request = PassNumberChangeRequest.objects.get()
        assert request.requested_foreigner_marker is True
        assert request.requested_has_youth_pass is True
        assert request.requested_number == ""
        assert request.note == "Laut Pass"
        assert request.status == "pending"
        entry = PlayerHistoryEntry.objects.get(action="markers_requested")
        assert entry.changes["foreigner_marker"] == {"old": False, "new": True}
        assert entry.changes["has_youth_pass"] == {"old": False, "new": True}

    # query-assertion-exempt: asserts the form error for a duplicate request, not a budget
    def test_a_second_change_request_is_refused_on_the_form(self):
        team_user = DBSetup().create_new_user(self.team.name, is_staff=False)
        self.client.force_login(team_user)
        response = self.client.post(
            self.url, self.data(foreigner_marker="on", change_note="Erster")
        )
        assert response.status_code == 302
        response = self.client.post(
            self.url,
            self.data(
                foreigner_marker="on",
                has_youth_pass="on",
                change_note="Zweiter",
            ),
        )
        assert response.status_code == 200
        assert PassNumberChangeRequest.objects.count() == 1
        assert "bereits ein Änderungsantrag offen" in response.content.decode()

    # query-assertion-exempt: asserts the jersey-number request, not a budget
    def test_team_manager_requests_a_jersey_number_change_from_the_player_form(self):
        from roster.service.pass_number_service import PassNumberService

        team_user = DBSetup().create_new_user(self.team.name, is_staff=False)
        self.client.force_login(team_user)
        response = self.client.post(
            self.url, self.data(jersey_number=11, change_note="Neue Nummer")
        )
        assert response.status_code == 302
        self.row.refresh_from_db()
        assert self.row.jersey_number == 7
        request = PassNumberChangeRequest.objects.get()
        assert request.requested_jersey_number == 11
        assert request.requested_number == ""
        assert request.requested_foreigner_marker is None
        assert request.requested_has_youth_pass is None
        entry = PlayerHistoryEntry.objects.get(action="jersey_number_requested")
        assert entry.changes["jersey_number"] == {"old": 7, "new": 11}

        PassNumberService().decide(request, self.staff, True, note="ok")
        self.row.refresh_from_db()
        assert self.row.jersey_number == 11
        assert PlayerHistoryEntry.objects.filter(
            action="jersey_number_approved"
        ).exists()

    # query-assertion-exempt: asserts the pass-number request, not a budget
    def test_team_manager_requests_a_pass_number_from_the_player_form(self):
        team_user = DBSetup().create_new_user(self.team.name, is_staff=False)
        self.client.force_login(team_user)

        response = self.client.post(
            self.url, self.data(pass_number="99999", change_note="Tippfehler")
        )

        assert response.status_code == 302
        self.row.player.refresh_from_db()
        assert self.row.player.pass_number == "12345"
        request = PassNumberChangeRequest.objects.get()
        assert request.requested_number == "99999"
        assert request.requested_foreigner_marker is None
        assert request.requested_has_youth_pass is None
        assert PlayerHistoryEntry.objects.filter(
            action="pass_number_requested"
        ).exists()

    # query-assertion-exempt: asserts the created player markers, not a budget
    def test_team_manager_sets_markers_while_creating_a_player(self):
        team_user = DBSetup().create_new_user(self.team.name, is_staff=False)
        self.client.force_login(team_user)
        create_url = reverse(ROSTER_PLAYER_CREATE)
        page = self.client.get(create_url)
        assert page.status_code == 200
        assert "foreigner_marker" in page.context["form"].fields
        assert "has_youth_pass" in page.context["form"].fields

        response = self.client.post(
            create_url,
            {
                "team": self.team.pk,
                "jersey_number": 11,
                "first_name": "New",
                "last_name": "Player",
                "year_of_birth": 2000,
                "sex": Person.MALE,
                "pass_number": "88888",
                "sideline_role": "",
                "foreigner_marker": "on",
                "has_youth_pass": "on",
            },
        )

        assert response.status_code == 302
        player = Player.objects.get(pass_number="88888")
        assert player.foreigner_marker is True
        assert player.has_youth_pass is True

    # query-assertion-exempt: renders the editable marker fields, not a budget
    def test_staff_sees_the_marker_fields_editable(self):
        self.client.force_login(self.staff)
        page = self.client.get(self.url)
        assert page.status_code == 200
        form = page.context["form"]
        assert form.fields["foreigner_marker"].disabled is False
        assert form.fields["has_youth_pass"].disabled is False

    # query-assertion-exempt: asserts form construction and non-committed save, not a budget
    def test_form_without_instance_and_uncommitted_save_are_clean(self):
        from roster.forms import PlayerlistUpdateForm

        assert (
            PlayerlistUpdateForm(initial={"user": self.staff})
            .fields["foreigner_marker"]
            .initial
            is None
        )
        form = PlayerlistUpdateForm(
            instance=self.row,
            can_edit_markers=True,
            initial={"user": self.staff},
            data=self.data(foreigner_marker="on"),
        )
        assert form.is_valid()
        playerlist = form.save(commit=False)
        assert playerlist.player.foreigner_marker is True

    # query-assertion-exempt: asserts the RBAC-ON league grant outcome, not a budget
    def test_a_league_admin_may_set_markers_with_rbac_on(self):
        world = World()
        row = PlayerlistFactory(
            team=world.x,
            jersey_number=8,
            player__pass_number="54321",
            player__person__first_name="Max",
            player__person__last_name="Muster",
            player__person__year_of_birth=1995,
            player__person__sex=Person.MALE,
        )
        league_admin = world.user_with(
            "marker-league-admin", preset="LEAGUE_ADMIN", league=world.a
        ).user
        set_rollout(league="all", area="rosters", mode=ON)
        self.client.force_login(league_admin)
        pin_request_path_caches()
        url = reverse(ROSTER_PLAYER_UPDATE, kwargs={"pk": row.pk})
        response = self.client.post(
            url,
            {
                "team": world.x.pk,
                "jersey_number": 8,
                "first_name": "Max",
                "last_name": "Muster",
                "year_of_birth": 1995,
                "sex": Person.MALE,
                "pass_number": "54321",
                "sideline_role": "",
                "foreigner_marker": "on",
            },
        )
        assert response.status_code == 302
        row.player.refresh_from_db()
        assert row.player.foreigner_marker is True
        assert row.player.has_youth_pass is False

    # query-assertion-exempt: asserts the create form's uncommitted save, not a budget
    def test_create_form_save_without_commit_keeps_the_markers(self):
        from roster.forms import PlayerlistCreateForm

        form = PlayerlistCreateForm(
            initial={"user": self.staff},
            data={
                "team": self.team.pk,
                "jersey_number": 12,
                "first_name": "Uncommitted",
                "last_name": "Creator",
                "year_of_birth": 2001,
                "sex": Person.FEMALE,
                "pass_number": "77777",
                "sideline_role": "",
                "foreigner_marker": "on",
                "has_youth_pass": "on",
            },
        )
        assert form.is_valid(), form.errors
        playerlist = form.save(commit=False)
        assert playerlist.player.foreigner_marker is True
        assert playerlist.player.has_youth_pass is True

    # query-assertion-exempt: asserts the decision page shows requested markers, not a budget
    def test_the_decision_page_shows_requested_markers(self):
        from roster.constants import ROSTER_PASS_NUMBER, ROSTER_PASS_NUMBER_DECIDE

        team_user = DBSetup().create_new_user(self.team.name, is_staff=False)
        self.client.force_login(team_user)
        self.client.post(
            self.url,
            self.data(foreigner_marker="on", change_note="Laut Pass"),
        )
        request = PassNumberChangeRequest.objects.get()
        self.client.force_login(self.staff)
        page = self.client.get(
            reverse(ROSTER_PASS_NUMBER_DECIDE, kwargs={"pk": request.pk})
        )
        body = page.content.decode()
        assert "Beantragt" in body
        assert "A – Ausländerkennzeichnung" in body
        assert "Feld" not in body
        assert ">Ja<" in body
        self.client.force_login(team_user)
        form_page = self.client.get(
            reverse(ROSTER_PASS_NUMBER, kwargs={"pk": self.row.pk})
        )
        assert "Offener Antrag:" in form_page.content.decode()
        assert "A ja" in form_page.content.decode()
