"""Club-manager referee reassignment (#3242) and its club history audit."""

from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from access.models import SYSTEM, Grant
from access.service.rollout import set_rollout
from access.tests.world import World
from gamedays.models import ClubHistoryEntry
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.models import Official
from officials.service.moodle.moodle_api import MoodleApiException


class ClubRefereeReassignTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        w = cls.w
        cls.club = w.club_a
        cls.other_club = w.club_b
        cls.team_x = w.x
        cls.team_y = w.y
        cls.other_team = w.z
        cls.official = Official.objects.create(
            first_name="Anna",
            last_name="Alpha",
            team=cls.team_x,
            external_id="8101",
        )
        cls.unlinked = Official.objects.create(
            first_name="Berta", last_name="Beta", team=cls.team_x
        )
        cls.other_official = Official.objects.create(
            first_name="Dora", last_name="Delta", team=cls.other_team
        )
        cls.clubless_team = type(cls.team_x).objects.create(
            name="No Club Team",
            description="No Club Team",
            location="x",
        )
        cls.manager = User.objects.create_user("reassign-manager")
        Grant.objects.grant(
            cls.manager, preset="CLUB_MANAGER", club=cls.club, by=SYSTEM
        )
        cls.other_manager = User.objects.create_user("reassign-other-manager")
        Grant.objects.grant(
            cls.other_manager, preset="CLUB_MANAGER", club=cls.other_club, by=SYSTEM
        )
        cls.league_admin = User.objects.create_user("reassign-la")
        Grant.objects.grant(
            cls.league_admin, preset="LEAGUE_ADMIN", league=w.a, by=SYSTEM
        )
        cls.other_league_admin = User.objects.create_user("reassign-other-la")
        Grant.objects.grant(
            cls.other_league_admin, preset="LEAGUE_ADMIN", league=w.b, by=SYSTEM
        )
        cls.team_manager = User.objects.create_user("reassign-tm")
        Grant.objects.grant(
            cls.team_manager, preset="TEAM_MANAGER", team=cls.team_x, by=SYSTEM
        )
        cls.staff = User.objects.create_user("reassign-staff", is_staff=True)
        cls.regular = User.objects.create_user("reassign-regular")

    def setUp(self):
        pin_request_path_caches()
        set_rollout(league="all", area="gamedays", mode="on")

    def url(self, club=None):
        return reverse(
            "club-referee-reassign", kwargs={"slug": (club or self.club).slug}
        )

    def post(self, official=None, team=None, club=None, **extra):
        data = {
            "official_id": (official if official is not None else self.official).pk,
            "team_id": (team if team is not None else self.team_y).pk,
        }
        data.update(extra)
        return self.client.post(self.url(club), data)

    def assert_unchanged(self, official=None):
        official = official or self.official
        official.refresh_from_db()
        assert official.team_id == self.team_x.pk
        assert not ClubHistoryEntry.objects.filter(club=self.club).exists()

    # query-assertion-exempt: access matrix outcome
    def test_anonymous_and_unauthorised_users_are_refused(self):
        self.client.logout()
        anonymous = self.post()
        assert anonymous.status_code == 302
        assert anonymous["Location"].startswith(reverse("login"))
        for user in (
            self.regular,
            self.team_manager,
            self.other_manager,
            self.other_league_admin,
        ):
            self.client.force_login(user)
            response = self.post()
            assert response.status_code == 403, user
            self.assert_unchanged()

    # query-assertion-exempt: ownership refusal outcome
    def test_crafted_posts_cannot_move_another_clubs_official_or_into_its_team(self):
        self.client.force_login(self.manager)
        response = self.post(official=self.other_official, team=self.team_y)
        assert response.status_code == 403
        self.other_official.refresh_from_db()
        assert self.other_official.team_id == self.other_team.pk
        assert not ClubHistoryEntry.objects.filter(club=self.club).exists()

        response = self.post(official=self.official, team=self.other_team)
        assert response.status_code == 403
        self.assert_unchanged()

        response = self.post(official=self.official, team=self.clubless_team)
        assert response.status_code == 403
        self.assert_unchanged()

        response = self.post(club=self.other_club)
        assert response.status_code == 403
        self.assert_unchanged()

    # query-assertion-exempt: successful reassignment outcome
    def test_club_manager_reassigns_within_club_and_writes_one_history_entry(self):
        self.client.force_login(self.manager)
        response = self.post()
        assert response.status_code == 302
        assert response["Location"] == reverse(
            "club-detail", kwargs={"slug": self.club.slug}
        )
        self.official.refresh_from_db()
        assert self.official.team_id == self.team_y.pk
        entry = ClubHistoryEntry.objects.get(club=self.club)
        assert entry.action == "referee_reassigned"
        assert entry.actor == self.manager
        assert entry.changes["referee"] == {
            "id": self.official.pk,
            "name": "Anna Alpha",
        }
        assert entry.changes["team"] == {
            "old": self.team_x.description,
            "new": self.team_y.description,
        }
        assert entry.note == "teammanager.club_referees.audit_note"
        assert not ClubHistoryEntry.objects.filter(club=self.other_club).exists()

        pin_request_path_caches()
        history = self.client.get(
            reverse("club-history", kwargs={"slug": self.club.slug})
        ).content.decode()
        assert "Schiedsrichter neu zugeordnet" in history
        assert f"{self.team_x.description} → {self.team_y.description}" in history
        assert f"Anna Alpha (#{self.official.pk})" in history
        assert "Schiedsrichter vom Vereinsmanager neu zugeordnet" in history

        english = self.client.get(
            reverse("club-history", kwargs={"slug": self.club.slug}),
            HTTP_ACCEPT_LANGUAGE="en",
        ).content.decode()
        assert "Referee reassigned by the club manager" in english

    # query-assertion-exempt: no-op refusal outcome
    def test_same_team_is_a_noop_without_history(self):
        self.client.force_login(self.manager)
        response = self.post(team=self.team_x)
        assert response.status_code == 302
        self.assert_unchanged()

    # query-assertion-exempt: mixing authorization outcomes
    @override_settings(AUTHZ_CONTEXT=True)
    def test_league_admin_is_preserved_and_staff_stays_legacy_while_off(self):
        self.client.force_login(self.league_admin)
        with self.assertNumQueries(12):
            response = self.post(official=self.unlinked)
        assert response.status_code == 302
        self.unlinked.refresh_from_db()
        assert self.unlinked.team_id == self.team_y.pk
        assert (
            ClubHistoryEntry.objects.filter(
                club=self.club, actor=self.league_admin, action="referee_reassigned"
            ).count()
            == 1
        )
        # a league admin of another league is refused on this club
        self.client.force_login(self.other_league_admin)
        assert self.post().status_code == 403

        # staff is the legacy rule while the area is off, and a grant decides on
        self.client.force_login(self.staff)
        set_rollout(league=self.w.a, area="gamedays", mode="off")
        response = self.post(team=self.team_y)
        assert response.status_code == 302
        self.official.refresh_from_db()
        assert self.official.team_id == self.team_y.pk
        assert (
            ClubHistoryEntry.objects.filter(
                club=self.club, actor=self.staff, action="referee_reassigned"
            ).count()
            == 1
        )
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        assert self.post(team=self.team_x).status_code == 403

    # query-assertion-exempt: missing posted ids outcome
    def test_missing_or_malformed_ids_never_crash_or_write(self):
        self.client.force_login(self.manager)
        for data in (
            {},
            {"official_id": "abc", "team_id": self.team_y.pk},
            {"official_id": self.official.pk, "team_id": "abc"},
            {"official_id": 999999, "team_id": self.team_y.pk},
            {"official_id": self.official.pk, "team_id": 999999},
        ):
            response = self.client.post(self.url(), data)
            assert response.status_code in (400, 404), data
        self.assert_unchanged()

    # query-assertion-exempt: write-back off outcome; history is asserted above
    @override_settings(AUTHZ_CONTEXT=False)
    @patch("officials.service.moodle.team_writeback.MoodleApi")
    def test_writeback_is_off_by_default_and_changes_only_locally(self, api_cls):
        self.client.force_login(self.manager)
        with self.assertNumQueries(31):
            response = self.client.post(self.url(), self.data(), follow=True)
        assert response.status_code == 200
        api_cls.assert_not_called()
        self.official.refresh_from_db()
        assert self.official.team_id == self.team_y.pk
        assert ClubHistoryEntry.objects.filter(club=self.club).count() == 1
        content = response.content.decode()
        assert "Moodle-Abgleich deaktiviert" in content
        assert f"{self.official.first_name} {self.official.last_name}" in content
        assert f"Team {self.team_y.description}" in content

    # query-assertion-exempt: write-back failure outcome; history is asserted above
    @override_settings(MOODLE_TEAM_WRITEBACK_ENABLED=True, AUTHZ_CONTEXT=False)
    @patch("officials.service.moodle.team_writeback.MoodleApi")
    def test_linked_official_is_written_to_moodle_with_the_new_team(self, api_cls):
        api_cls.return_value.update_user_team.return_value = []
        self.client.force_login(self.manager)
        with self.assertNumQueries(31):
            response = self.client.post(self.url(), self.data(), follow=True)
        assert response.status_code == 200
        api_cls.return_value.update_user_team.assert_called_once_with(
            self.official.external_id,
            self.team_y.description,
            self.team_y.pk,
        )
        self.official.refresh_from_db()
        assert self.official.team_id == self.team_y.pk
        assert "mit Moodle abgeglichen" in response.content.decode()
        assert ClubHistoryEntry.objects.filter(club=self.club).count() == 1

    # query-assertion-exempt: unlinked outcome; history is asserted above
    @override_settings(MOODLE_TEAM_WRITEBACK_ENABLED=True, AUTHZ_CONTEXT=False)
    @patch("officials.service.moodle.team_writeback.MoodleApi")
    def test_unlinked_official_changes_locally_and_is_flagged(self, api_cls):
        self.client.force_login(self.manager)
        with self.assertNumQueries(31):
            response = self.client.post(
                self.url(), self.data(official=self.unlinked), follow=True
            )
        assert response.status_code == 200
        api_cls.assert_not_called()
        self.unlinked.refresh_from_db()
        assert self.unlinked.team_id == self.team_y.pk
        assert ClubHistoryEntry.objects.filter(club=self.club).count() == 1
        assert "nicht mit Moodle verknüpft" in response.content.decode()

    # query-assertion-exempt: failed write-back outcome; history is asserted above
    @override_settings(
        MOODLE_TEAM_WRITEBACK_ENABLED=True,
        AUTHZ_CONTEXT=False,
        MOODLE_URL="https://offd.example",
        MOODLE_WSTOKEN="SECRET_TOKEN",
    )
    @patch("officials.service.moodle.team_writeback.MoodleApi")
    def test_writeback_failure_keeps_local_change_and_flags_without_token(
        self, api_cls
    ):
        api_cls.return_value.update_user_team.side_effect = MoodleApiException(
            "invalidtoken SECRET_TOKEN https://offd.example"
        )
        self.client.force_login(self.manager)
        with self.assertNumQueries(31):
            response = self.client.post(self.url(), self.data(), follow=True)
        assert response.status_code == 200
        self.official.refresh_from_db()
        assert self.official.team_id == self.team_y.pk
        assert ClubHistoryEntry.objects.filter(club=self.club).count() == 1
        content = response.content.decode()
        assert "Moodle-Abgleich fehlgeschlagen" in content
        assert "invalidtoken" in content
        assert "SECRET_TOKEN" not in content
        assert "offd.example" not in content

    def data(self, official=None, team=None):
        return {
            "official_id": (official if official is not None else self.official).pk,
            "team_id": (team if team is not None else self.team_y).pk,
        }

    # query-assertion-exempt: server-side write recheck outcome
    def test_post_rechecks_the_club_permission_before_writing(self):
        self.client.force_login(self.manager)
        with patch(
            "teammanager.club_referees.ClubRefereeReassignView._allowed",
            return_value=False,
        ):
            response = self.client.post(self.url(), self.data())
        assert response.status_code == 403
        self.assert_unchanged()
