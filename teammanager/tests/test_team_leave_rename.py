"""Server-rendered team leave-club + rename workflow (#3266)."""

from datetime import timedelta
from types import SimpleNamespace
from unittest import mock
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import override

from access.models import SYSTEM, Grant
from access.service.rollout import set_rollout
from access.tests.world import World
from gamedays.models import (
    Club,
    ClubHistoryEntry,
    TeamLeaveRenameRequest,
    TeamNameHistory,
)
from gamedays.service.team_leave_rename_service import (
    create_team_leave_rename_request,
)
from gamedays.tests.setup_factories.factories import TeamFactory
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.models import Official
from teammanager.team_leave_rename import (
    can_decide_team_leave_rename,
    can_request_team_leave_rename,
)


class TeamLeaveRenameViewTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.team = cls.w.x
        cls.today = timezone.localdate()
        cls.la = cls.w.user_with("leave-la", preset="LEAGUE_ADMIN", league=cls.w.a).user
        cls.la_b = cls.w.user_with(
            "leave-la-b", preset="LEAGUE_ADMIN", league=cls.w.b
        ).user
        cls.club_manager = cls.w.user_with(
            "leave-cm", preset="CLUB_MANAGER", club=cls.w.club_a
        ).user
        cls.other_club_manager = cls.w.user_with(
            "leave-cm-b", preset="CLUB_MANAGER", club=cls.w.club_b
        ).user
        cls.team_manager = cls.w.user_with(
            "leave-tm", preset="TEAM_MANAGER", team=cls.team
        ).user
        cls.regular = User.objects.create_user("leave-regular")
        cls.staff = User.objects.create_user("leave-staff", is_staff=True)

    def setUp(self):
        pin_request_path_caches()
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        set_rollout(league=self.w.b, area="gamedays", mode="on")
        set_rollout(league=self.w.a, area="rosters", mode="on")
        set_rollout(league=self.w.b, area="rosters", mode="on")

    def create_url(self, team=None):
        return reverse(
            "team-leave-rename-create",
            kwargs={"team_id": (team or self.team).pk},
        )

    def detail_url(self, request):
        return reverse("team-leave-rename-detail", kwargs={"pk": request.pk})

    def list_url(self):
        return reverse("team-leave-rename-list")

    def form_data(self, **overrides):
        data = {
            "destination_club": self.w.club_b.pk,
            "new_name": "Team BA",
            "new_description": "Team BA",
            "new_display_name": "Team BA Brand",
            "reason": "Vereinswechsel und Umbenennung",
            "effective_date": self.today.isoformat(),
        }
        data.update(overrides)
        return data

    def make_request(self, **overrides):
        data = {
            "destination_club": self.w.club_b,
            "new_name": "Team BA",
            "new_description": "Team BA",
            "new_display_name": "Team BA Brand",
            "reason": "Vereinswechsel",
            "effective_date": self.today,
            "actor": self.club_manager,
        }
        data.update(overrides)
        return create_team_leave_rename_request(self.team, **data)


@override_settings(AUTHZ_CONTEXT=True)
class TeamLeaveRenameCreateViewTest(TeamLeaveRenameViewTestBase):
    # query-assertion-exempt: access matrix outcome
    def test_create_access_matrix(self):
        assert self.client.get(self.create_url()).status_code == 302
        for user, expected in (
            (self.club_manager, 200),
            (self.la, 200),
            (self.team_manager, 403),
            (self.other_club_manager, 403),
            (self.la_b, 403),
            (self.regular, 403),
        ):
            self.client.force_login(user)
            assert self.client.get(self.create_url()).status_code == expected, user

        set_rollout(league=self.w.a, area="gamedays", mode="off")
        set_rollout(league=self.w.b, area="gamedays", mode="off")
        self.client.force_login(self.staff)
        assert self.client.get(self.create_url()).status_code == 200
        self.client.force_login(self.regular)
        assert self.client.get(self.create_url()).status_code == 403

    # query-assertion-exempt: form validation outcome
    def test_create_form_missing_effective_date_is_invalid(self):
        self.client.force_login(self.club_manager)
        response = self.client.post(
            self.create_url(), self.form_data(effective_date="")
        )
        assert response.status_code == 200
        assert not TeamLeaveRenameRequest.objects.exists()

    # query-assertion-exempt: write refusal outcome
    def test_post_refuses_unauthorized_and_forged_team_ids(self):
        self.client.force_login(self.other_club_manager)
        assert self.client.post(self.create_url(), self.form_data()).status_code == 403
        assert not TeamLeaveRenameRequest.objects.exists()

        self.client.force_login(self.staff)
        with mock.patch(
            "teammanager.team_leave_rename.can_request_team_leave_rename",
            return_value=False,
        ):
            assert (
                self.client.post(self.create_url(), self.form_data()).status_code == 403
            )
        assert not TeamLeaveRenameRequest.objects.exists()
        assert (
            self.client.get(
                reverse("team-leave-rename-create", kwargs={"team_id": 999999})
            ).status_code
            == 404
        )

    # query-assertion-exempt: form validation outcome
    def test_create_request_success_and_validation_errors(self):
        self.client.force_login(self.club_manager)
        response = self.client.post(self.create_url(), self.form_data())
        assert response.status_code == 302
        created = TeamLeaveRenameRequest.objects.get()
        assert created.team == self.team
        assert created.status == TeamLeaveRenameRequest.STATUS_PENDING
        assert created.requested_by == self.club_manager
        assert created.source_club == self.w.club_a
        assert created.destination_club == self.w.club_b
        assert response["Location"] == self.detail_url(created)

        future = (self.today + timedelta(days=1)).isoformat()
        response = self.client.post(
            self.create_url(), self.form_data(effective_date=future)
        )
        assert response.status_code == 200
        assert TeamLeaveRenameRequest.objects.count() == 1

        response = self.client.post(
            self.create_url(),
            self.form_data(
                destination_club="",
                new_club_name="",
                new_name="X",
                new_description="X",
                new_display_name="",
            ),
        )
        assert response.status_code == 200
        assert TeamLeaveRenameRequest.objects.count() == 1

        response = self.client.post(
            self.create_url(),
            self.form_data(
                destination_club="",
                new_club_name="Brand New Club",
                new_club_city="Augsburg",
                new_club_homepage="https://new.example",
            ),
        )
        assert response.status_code == 302
        assert not Club.objects.filter(name="Brand New Club").exists()
        assert TeamLeaveRenameRequest.objects.count() == 2

        response = self.client.post(
            self.create_url(),
            self.form_data(
                destination_club="",
                new_club_name="Bad Club",
                new_club_homepage="ftp://bad",
            ),
        )
        assert response.status_code == 200
        assert TeamLeaveRenameRequest.objects.count() == 2

    # query-assertion-exempt: form validation outcome
    def test_create_form_requires_a_destination_or_a_new_club(self):
        self.client.force_login(self.club_manager)
        with override("de"):
            response = self.client.post(
                self.create_url(),
                self.form_data(
                    destination_club="",
                    new_name="Team Only Rename",
                    new_description="Team Only Rename",
                ),
            )
            content = response.content.decode()
        assert response.status_code == 200
        assert not TeamLeaveRenameRequest.objects.exists()
        assert (
            "Bitte wähle einen Zielverein aus oder lege einen neuen Verein an."
            in content
        )

    # query-assertion-exempt: template rendering outcome
    def test_create_form_renders_translated_labels_date_input_and_toggle(self):
        self.client.force_login(self.club_manager)
        with override("de"):
            response = self.client.get(self.create_url())
        content = response.content.decode()
        assert response.status_code == 200
        assert "Neuer Teamname" in content
        assert "Vereinswechsel" in content
        assert "Neuen Verein anlegen" in content
        assert "Wirksam ab" in content
        assert 'type="date"' in content
        assert 'id="new-club-section"' in content
        assert 'id="id_destination_club"' in content
        assert "syncNewClub" in content
        assert 'classList.toggle("d-none", selected)' in content
        assert "teammanager.team_leave_rename." not in content

    # query-assertion-exempt: form branch outcome for SG teams
    def test_sg_form_clean_does_not_require_a_destination_club(self):
        from teammanager.team_leave_rename import TeamLeaveRenameForm

        sg = TeamFactory(
            name="SG Form",
            description="SG Form",
            location="x",
            is_sg=True,
        )
        form = TeamLeaveRenameForm(
            data={
                "new_name": "SG Form Renamed",
                "new_description": "SG Form Renamed",
                "new_display_name": "",
                "reason": "Umbenennung",
                "effective_date": self.today.isoformat(),
            },
            team=sg,
        )
        assert form.is_valid(), form.errors


@override_settings(AUTHZ_CONTEXT=True)
class TeamLeaveRenameDetailViewTest(TeamLeaveRenameViewTestBase):
    # query-assertion-exempt: access matrix outcome
    def test_detail_access_matrix(self):
        leave_request = self.make_request()
        assert self.client.get(self.detail_url(leave_request)).status_code == 302
        for user, expected in (
            (self.la, 200),
            (self.club_manager, 200),
            (self.la_b, 403),
            (self.other_club_manager, 403),
            (self.team_manager, 403),
            (self.regular, 403),
        ):
            self.client.force_login(user)
            assert (
                self.client.get(self.detail_url(leave_request)).status_code == expected
            ), user
        self.client.force_login(self.staff)
        assert (
            self.client.get(
                reverse("team-leave-rename-detail", kwargs={"pk": 999999})
            ).status_code
            == 404
        )

    # query-assertion-exempt: write refusal outcome
    def test_only_league_admin_can_decide(self):
        leave_request = self.make_request()
        for user in (
            self.club_manager,
            self.other_club_manager,
            self.team_manager,
            self.la_b,
            self.regular,
        ):
            self.client.force_login(user)
            response = self.client.post(
                self.detail_url(leave_request),
                {"action": "approve", "note": "ok"},
            )
            assert response.status_code == 403, user
        leave_request.refresh_from_db()
        self.team.refresh_from_db()
        assert leave_request.status == TeamLeaveRenameRequest.STATUS_PENDING
        assert self.team.description == "X"

        self.client.force_login(self.la)
        response = self.client.post(
            self.detail_url(leave_request),
            {"action": "approve", "note": "ok"},
        )
        assert response.status_code == 302
        leave_request.refresh_from_db()
        self.team.refresh_from_db()
        assert leave_request.status == TeamLeaveRenameRequest.STATUS_APPROVED
        assert self.team.description == "Team BA"
        assert self.team.club == self.w.club_b
        assert TeamNameHistory.objects.filter(team=self.team).count() == 1

    # query-assertion-exempt: write refusal outcome
    def test_invalid_action_and_second_decision_are_rejected(self):
        leave_request = self.make_request()
        self.client.force_login(self.la)
        assert (
            self.client.post(
                self.detail_url(leave_request), {"action": "forged"}
            ).status_code
            == 400
        )
        assert (
            self.client.post(
                self.detail_url(leave_request), {"action": "approve"}
            ).status_code
            == 302
        )
        response = self.client.post(
            self.detail_url(leave_request), {"action": "approve"}
        )
        assert response.status_code == 400
        assert TeamNameHistory.objects.filter(team=self.team).count() == 1

    # query-assertion-exempt: reject outcome
    def test_reject_keeps_team_and_history_untouched(self):
        leave_request = self.make_request()
        self.client.force_login(self.la)
        response = self.client.post(
            self.detail_url(leave_request),
            {"action": "reject", "note": "Nicht genehmigt"},
        )
        assert response.status_code == 302
        leave_request.refresh_from_db()
        self.team.refresh_from_db()
        assert leave_request.status == TeamLeaveRenameRequest.STATUS_REJECTED
        assert leave_request.decision_note == "Nicht genehmigt"
        assert self.team.description == "X"
        assert not TeamNameHistory.objects.exists()
        assert not ClubHistoryEntry.objects.exists()

    # query-assertion-exempt: approval outcome and rendered UI
    def test_approval_creates_new_club_and_flags_unlinked_official(self):
        official = Official.objects.create(
            first_name="Uli", last_name="Unlinked", team=self.team
        )
        leave_request = self.make_request(
            destination_club=None,
            new_club_data={
                "name": "Brand New Club",
                "display_name": "Brand New",
                "homepage": "https://new.example",
                "city": "Augsburg",
            },
        )
        self.client.force_login(self.la)
        with override("de"):
            response = self.client.post(
                self.detail_url(leave_request),
                {"action": "approve", "note": "ok"},
                follow=True,
            )
        assert response.status_code == 200
        self.team.refresh_from_db()
        new_club = Club.objects.get(name="Brand New Club")
        assert self.team.club == new_club
        leave_request.refresh_from_db()
        assert leave_request.destination_club == new_club
        assert leave_request.moodle_sync_results == [
            {
                "official_id": official.pk,
                "name": "Uli Unlinked",
                "external_id": False,
                "status": "disabled",
                "error": "",
            }
        ]
        content = response.content.decode()
        assert "Nicht mit Moodle verknüpft" in content

    # query-assertion-exempt: list filtering outcome
    def test_list_shows_only_accessible_requests(self):
        leave_request = self.make_request()
        self.client.force_login(self.la)
        response = self.client.get(self.list_url())
        assert response.status_code == 200
        assert self.detail_url(leave_request) in response.content.decode()

        self.client.force_login(self.la_b)
        response = self.client.get(self.list_url())
        assert response.status_code == 200
        assert self.detail_url(leave_request) not in response.content.decode()

        self.client.force_login(self.club_manager)
        response = self.client.get(self.list_url())
        assert self.detail_url(leave_request) in response.content.decode()

    # query-assertion-exempt: list filtering outcome
    def test_list_accepts_all_and_unknown_status(self):
        leave_request = self.make_request()
        self.client.force_login(self.la)
        response = self.client.get(self.list_url() + "?status=all")
        assert self.detail_url(leave_request) in response.content.decode()
        response = self.client.get(self.list_url() + "?status=bogus")
        assert response.context["status"] == "pending"

    # query-assertion-exempt: conditional link content
    def test_team_detail_links_to_workflow_only_for_eligible_users(self):
        url = reverse("teamdetail", kwargs={"team_id": self.team.pk})
        self.client.force_login(self.club_manager)
        assert self.create_url() in self.client.get(url).content.decode()
        self.client.force_login(self.regular)
        assert self.create_url() not in self.client.get(url).content.decode()

    # query-assertion-exempt: former-name hint rendering
    def test_team_detail_shows_formerly_hint(self):
        from datetime import date

        from gamedays.models import TeamNameHistory

        TeamNameHistory.objects.create(
            team=self.team,
            description="Team A",
            name="Team A",
            valid_until=date(2026, 1, 1),
        )
        self.client.force_login(self.club_manager)
        with override("de"):
            content = self.client.get(
                reverse("teamdetail", kwargs={"team_id": self.team.pk})
            ).content.decode()
        assert "ehemals Team A" in content

    # query-assertion-exempt: static template markup and status routing
    def test_status_tabs_use_path_urls_and_accept_status_path(self):
        leave_request = self.make_request()
        self.client.force_login(self.la)
        all_url = reverse("team-leave-rename-status", kwargs={"status": "all"})
        response = self.client.get(all_url)
        assert response.status_code == 200
        content = response.content.decode()
        assert self.detail_url(leave_request) in content
        assert all_url in content
        assert "?status=" not in content

        legacy = self.client.get(self.list_url() + "?status=all")
        assert self.detail_url(leave_request) in legacy.content.decode()

    # query-assertion-exempt: static template markup
    def test_main_button_grows_beside_cancel_or_reject(self):
        leave_request = self.make_request()
        self.client.force_login(self.la)
        for url, second_button in (
            (self.create_url(), '<a class="btn btn-outline-danger"'),
            (self.detail_url(leave_request), '<button class="btn btn-danger"'),
        ):
            content = self.client.get(url).content.decode()
            assert '<button class="btn btn-success flex-grow-1"' in content
            assert second_button in content


class TeamLeaveRenameAccessHelperTest(TestCase):
    def setUp(self):
        self.request = SimpleNamespace(
            user=SimpleNamespace(is_authenticated=True, is_staff=False)
        )
        self.sg_team = SimpleNamespace(
            is_sg=True,
            sg_clubs=SimpleNamespace(all=lambda: [object()]),
        )
        self.club_team = SimpleNamespace(is_sg=False, club_id=1, club=object())

    # query-assertion-exempt: branch truth table with mocked kernel calls
    def test_can_request_handles_anonymous_and_sg_branches(self):
        assert (
            can_request_team_leave_rename(SimpleNamespace(user=None), self.club_team)
            is False
        )
        anonymous = SimpleNamespace(user=SimpleNamespace(is_authenticated=False))
        assert can_request_team_leave_rename(anonymous, self.club_team) is False
        with (
            patch(
                "teammanager.team_leave_rename.actor_for", return_value=(object(), None)
            ),
            patch(
                "teammanager.team_leave_rename.current_league_ids",
                return_value=[],
            ),
            patch("teammanager.team_leave_rename.decide", return_value=True),
        ):
            assert can_request_team_leave_rename(self.request, self.sg_team) is True
        with (
            patch(
                "teammanager.team_leave_rename.actor_for", return_value=(object(), None)
            ),
            patch(
                "teammanager.team_leave_rename.current_league_ids",
                return_value=[1],
            ),
            patch(
                "teammanager.team_leave_rename.decide",
                side_effect=[False, False],
            ),
        ):
            assert can_request_team_leave_rename(self.request, self.sg_team) is False
        with (
            patch(
                "teammanager.team_leave_rename.actor_for", return_value=(object(), None)
            ),
            patch(
                "teammanager.team_leave_rename.current_league_ids",
                return_value=[],
            ),
            patch("teammanager.team_leave_rename.decide", return_value=False),
        ):
            assert can_request_team_leave_rename(self.request, self.club_team) is False
        with (
            patch(
                "teammanager.team_leave_rename.actor_for", return_value=(object(), None)
            ),
            patch(
                "teammanager.team_leave_rename.current_league_ids",
                return_value=[1],
            ),
            patch("teammanager.team_leave_rename.decide", return_value=True),
        ):
            clubless = SimpleNamespace(is_sg=False, club_id=None)
            assert can_request_team_leave_rename(self.request, clubless) is True

    # query-assertion-exempt: branch truth table with mocked kernel calls
    def test_can_decide_handles_anonymous_league_and_platform_branches(self):
        assert (
            can_decide_team_leave_rename(SimpleNamespace(user=None), self.club_team)
            is False
        )
        anonymous = SimpleNamespace(user=SimpleNamespace(is_authenticated=False))
        assert can_decide_team_leave_rename(anonymous, self.club_team) is False
        with (
            patch(
                "teammanager.team_leave_rename.actor_for", return_value=(object(), None)
            ),
            patch(
                "teammanager.team_leave_rename.current_league_ids",
                return_value=[],
            ),
            patch("teammanager.team_leave_rename.decide", return_value=True),
        ):
            assert can_decide_team_leave_rename(self.request, self.club_team) is True
        with (
            patch(
                "teammanager.team_leave_rename.actor_for", return_value=(object(), None)
            ),
            patch(
                "teammanager.team_leave_rename.current_league_ids",
                return_value=[1, 2],
            ),
            patch(
                "teammanager.team_leave_rename.decide",
                side_effect=[False, True],
            ),
        ):
            assert can_decide_team_leave_rename(self.request, self.club_team) is True
        with (
            patch(
                "teammanager.team_leave_rename.actor_for", return_value=(object(), None)
            ),
            patch(
                "teammanager.team_leave_rename.current_league_ids",
                return_value=[1],
            ),
            patch("teammanager.team_leave_rename.decide", return_value=False),
        ):
            assert can_decide_team_leave_rename(self.request, self.club_team) is False
