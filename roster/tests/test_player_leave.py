"""Soft leave + reactivation (plan Phase 1)."""

from datetime import date
from http import HTTPStatus
from unittest import mock
import re

from django.test import TestCase
from django.urls import reverse

from gamedays.models import Season
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from roster.models import PlayerHistoryEntry, Playerlist, PlayerlistGameday
from roster.tests.setup_factories.db_setup_roster import DbSetupRoster
from roster.constants import (
    ROSTER_PLAYER_HISTORY,
    ROSTER_PLAYER_LEAVE,
    ROSTER_PLAYER_REACTIVATE,
    ROSTER_PLAYER_DELETE,
    ROSTER_LIST,
    ROSTER_LIST_FOR_SEASON,
    ROSTER_PLAYER_UPDATE,
)


class TestPlayerlistLeaveView(TestCase):
    def setUp(self):
        pin_request_path_caches()

    def _setup(self):
        team, playerlist, _, _ = DbSetupRoster.create_playerlist_for_team()
        user = DBSetup().create_new_user(team.name, is_staff=False)
        self.client.force_login(user)
        return playerlist, team

    def test_leave_sets_left_on_and_reason_and_deletes_nothing(self):
        playerlist, team = self._setup()
        player_id = playerlist.player_id
        gameday_count = PlayerlistGameday.objects.filter(playerlist=playerlist).count()
        url = reverse(ROSTER_PLAYER_LEAVE, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(12):
            response = self.client.post(url, {"reason": "retired"})
        assert response.status_code == HTTPStatus.FOUND
        playerlist.refresh_from_db()
        assert playerlist.left_on is not None
        assert playerlist.left_reason == "retired"
        assert Playerlist.objects.filter(pk=playerlist.pk).exists()
        assert (
            PlayerlistGameday.objects.filter(playerlist=playerlist).count()
            == gameday_count
        )
        assert (
            PlayerHistoryEntry.objects.filter(
                action="left", player_id=player_id
            ).count()
            == 1
        )

    def test_leave_requires_a_valid_reason(self):
        playerlist, team = self._setup()
        url = reverse(ROSTER_PLAYER_LEAVE, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(8):
            response = self.client.post(url, {})
        assert response.status_code == HTTPStatus.OK
        playerlist.refresh_from_db()
        assert playerlist.left_on is None
        assert playerlist.left_reason == ""
        assert PlayerHistoryEntry.objects.count() == 0

    def test_leave_get_renders_the_confirmation_form(self):
        playerlist, team = self._setup()
        url = reverse(ROSTER_PLAYER_LEAVE, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(8):
            response = self.client.get(url)
        assert response.status_code == HTTPStatus.OK
        assert b"Als ausgetreten markieren" in response.content

    def test_leave_denied_to_outsider(self):
        team, playerlist, _, _ = DbSetupRoster.create_playerlist_for_team()
        outsider = DBSetup().create_new_user("leave-outsider", is_staff=False)
        self.client.force_login(outsider)
        url = reverse(ROSTER_PLAYER_LEAVE, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(6):
            response = self.client.post(url, {"reason": "retired"})
        assert response.status_code == HTTPStatus.FORBIDDEN
        playerlist.refresh_from_db()
        assert playerlist.left_on is None
        assert PlayerHistoryEntry.objects.count() == 0

    def test_leave_is_a_noop_for_an_already_left_row(self):
        playerlist, team = self._setup()
        playerlist.left_on = date(2026, 1, 1)
        playerlist.left_reason = "retired"
        playerlist.save(update_fields=["left_on", "left_reason"])
        PlayerHistoryEntry.objects.create(
            player=playerlist.player, playerlist=playerlist, action="left"
        )
        url = reverse(ROSTER_PLAYER_LEAVE, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(5):
            response = self.client.post(url, {"reason": "other"})
        assert response.status_code == HTTPStatus.FOUND
        playerlist.refresh_from_db()
        assert playerlist.left_on == date(2026, 1, 1)
        assert playerlist.left_reason == "retired"
        assert PlayerHistoryEntry.objects.filter(action="left").count() == 1

    def test_leave_rolls_back_the_roster_change_when_history_fails(self):
        playerlist, team = self._setup()
        url = reverse(ROSTER_PLAYER_LEAVE, kwargs={"pk": playerlist.pk})
        with mock.patch(
            "roster.views.RosterHistoryService.record",
            side_effect=RuntimeError("history down"),
        ):
            with self.assertNumQueries(10):
                with self.assertRaises(RuntimeError):
                    self.client.post(url, {"reason": "retired"})
        playerlist.refresh_from_db()
        assert playerlist.left_on is None
        assert playerlist.left_reason == ""
        assert PlayerHistoryEntry.objects.count() == 0

    def test_roster_shows_the_left_reason(self):
        playerlist, team = self._setup()
        leave_url = reverse(ROSTER_PLAYER_LEAVE, kwargs={"pk": playerlist.pk})
        self.client.post(leave_url, {"reason": "retired"})
        roster_url = reverse(ROSTER_LIST, kwargs={"pk": team.pk})
        # 9: one query for the season selector, and the dead ``years`` query is
        # gone; this team has no season, so the roster falls back to the
        # calendar year. The count stays flat with the number of rows -- see
        # roster/tests/test_roster_season.py.
        with self.assertNumQueries(10):
            response = self.client.get(roster_url)
        assert response.status_code == HTTPStatus.OK
        assert "Hat aufgehört zu spielen".encode() in response.content


class TestPlayerlistReactivateView(TestCase):
    def setUp(self):
        pin_request_path_caches()

    def _setup(self):
        team, playerlist, _, _ = DbSetupRoster.create_playerlist_for_team()
        playerlist.left_on = date(2026, 1, 1)
        playerlist.left_reason = "retired"
        playerlist.save(update_fields=["left_on", "left_reason"])
        user = DBSetup().create_new_user(team.name, is_staff=False)
        self.client.force_login(user)
        return playerlist, team

    def test_reactivate_clears_leave_and_keeps_gamedays(self):
        playerlist, team = self._setup()
        player_id = playerlist.player_id
        gameday_count = PlayerlistGameday.objects.filter(playerlist=playerlist).count()
        url = reverse(ROSTER_PLAYER_REACTIVATE, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(12):
            response = self.client.post(url)
        assert response.status_code == HTTPStatus.FOUND
        playerlist.refresh_from_db()
        assert playerlist.left_on is None
        assert playerlist.left_reason == ""
        assert (
            PlayerlistGameday.objects.filter(playerlist=playerlist).count()
            == gameday_count
        )
        assert (
            PlayerHistoryEntry.objects.filter(
                action="reactivated", player_id=player_id
            ).count()
            == 1
        )

    def test_reactivate_is_a_noop_for_an_active_row(self):
        team, playerlist, _, _ = DbSetupRoster.create_playerlist_for_team()
        user = DBSetup().create_new_user(team.name, is_staff=False)
        self.client.force_login(user)
        url = reverse(ROSTER_PLAYER_REACTIVATE, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(5):
            response = self.client.post(url)
        assert response.status_code == HTTPStatus.FOUND
        playerlist.refresh_from_db()
        assert playerlist.left_on is None
        assert PlayerHistoryEntry.objects.count() == 0

    def test_reactivate_denied_to_outsider(self):
        team, playerlist, _, _ = DbSetupRoster.create_playerlist_for_team()
        playerlist.left_on = date(2026, 1, 1)
        playerlist.left_reason = "retired"
        playerlist.save(update_fields=["left_on", "left_reason"])
        outsider = DBSetup().create_new_user("reactivate-outsider", is_staff=False)
        self.client.force_login(outsider)
        url = reverse(ROSTER_PLAYER_REACTIVATE, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(6):
            response = self.client.post(url)
        assert response.status_code == HTTPStatus.FORBIDDEN
        playerlist.refresh_from_db()
        assert playerlist.left_on == date(2026, 1, 1)
        assert PlayerHistoryEntry.objects.count() == 0

    def test_reactivate_rolls_back_the_roster_change_when_history_fails(self):
        playerlist, team = self._setup()
        url = reverse(ROSTER_PLAYER_REACTIVATE, kwargs={"pk": playerlist.pk})
        with mock.patch(
            "roster.views.RosterHistoryService.record",
            side_effect=RuntimeError("history down"),
        ):
            with self.assertNumQueries(10):
                with self.assertRaises(RuntimeError):
                    self.client.post(url)
        playerlist.refresh_from_db()
        assert playerlist.left_on == date(2026, 1, 1)
        assert playerlist.left_reason == "retired"
        assert PlayerHistoryEntry.objects.count() == 0

    def test_reactivate_rejects_get(self):
        playerlist, team = self._setup()
        url = reverse(ROSTER_PLAYER_REACTIVATE, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(5):
            response = self.client.get(url)
        assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED


class TestRosterActionsReturnToTheSeasonTheyStartedIn(TestCase):
    """Leave/update/reactivate return to the season the action was taken in.

    They used to redirect to ``passcheck-roster-list``, the team's *current*
    season, so acting on a player in the 2025 view landed the user in 2026. The
    season now travels as a path segment (``.../leave/season/5/``); the older
    ``?season=`` form is still read, and both fall back to the row's own season.
    """

    def test_a_season_scoped_action_url_returns_to_that_season(self):
        url = reverse(
            ROSTER_PLAYER_LEAVE,
            kwargs={"pk": self.playerlist.pk, "season_id": self.season.pk},
        )

        # the write gate decides (rollout lookup), then the leave writes
        with self.assertNumQueries(12):
            response = self.client.post(url, {"reason": "retired"})

        assert response.status_code == HTTPStatus.FOUND
        assert response.url == reverse(
            ROSTER_LIST_FOR_SEASON,
            kwargs={"pk": self.team.pk, "season_id": self.season.pk},
        )

    def setUp(self):
        pin_request_path_caches()
        self.team, self.playerlist, _, _ = DbSetupRoster.create_playerlist_for_team()
        self.season = Season(name="Saison 2025", slug="2025")
        self.season.save()
        user = DBSetup().create_new_user(self.team.name, is_staff=False)
        self.client.force_login(user)

    def _season_url(self):
        return reverse(
            ROSTER_LIST_FOR_SEASON,
            kwargs={"pk": self.team.pk, "season_id": self.season.pk},
        )

    def test_leaving_a_row_from_a_season_roster_returns_to_that_season(self):
        url = reverse(ROSTER_PLAYER_LEAVE, kwargs={"pk": self.playerlist.pk})

        with self.assertNumQueries(12):
            response = self.client.post(
                f"{url}?season={self.season.pk}", {"reason": "retired"}
            )

        assert response.status_code == HTTPStatus.FOUND
        assert response.url == self._season_url()

    def test_reactivating_returns_to_the_posted_season(self):
        self.playerlist.left_on = date(2026, 1, 1)
        self.playerlist.left_reason = "retired"
        self.playerlist.save(update_fields=["left_on", "left_reason"])
        url = reverse(ROSTER_PLAYER_REACTIVATE, kwargs={"pk": self.playerlist.pk})

        with self.assertNumQueries(12):
            response = self.client.post(url, {"season": str(self.season.pk)})

        assert response.status_code == HTTPStatus.FOUND
        assert response.url == self._season_url()

    def test_updating_a_seasoned_row_returns_to_its_season(self):
        self.playerlist.season = self.season
        self.playerlist.save(update_fields=["season"])
        person = self.playerlist.player.person
        url = reverse(ROSTER_PLAYER_UPDATE, kwargs={"pk": self.playerlist.pk})

        with self.assertNumQueries(19):
            response = self.client.post(
                url,
                {
                    "first_name": person.first_name,
                    "last_name": person.last_name,
                    "year_of_birth": person.year_of_birth,
                    "sex": person.sex,
                    "pass_number": self.playerlist.player.pass_number,
                    "team": self.team.pk,
                    "jersey_number": self.playerlist.jersey_number or 7,
                },
            )

        assert response.status_code == HTTPStatus.FOUND
        assert response.url == self._season_url()

    def test_a_junk_season_parameter_falls_back_to_the_rows_season(self):
        self.playerlist.season = self.season
        self.playerlist.save(update_fields=["season"])
        url = reverse(ROSTER_PLAYER_LEAVE, kwargs={"pk": self.playerlist.pk})

        with self.assertNumQueries(12):
            response = self.client.post(
                f"{url}?season=keine-saison", {"reason": "retired"}
            )

        assert response.status_code == HTTPStatus.FOUND
        assert response.url == self._season_url()

    def test_a_row_without_any_season_returns_to_the_plain_roster(self):
        url = reverse(ROSTER_PLAYER_LEAVE, kwargs={"pk": self.playerlist.pk})

        with self.assertNumQueries(12):
            response = self.client.post(url, {"reason": "retired"})

        assert response.status_code == HTTPStatus.FOUND
        assert response.url == reverse(ROSTER_LIST, kwargs={"pk": self.team.pk})

    def test_the_history_back_link_keeps_the_season(self):
        url = reverse(ROSTER_PLAYER_HISTORY, kwargs={"pk": self.playerlist.pk})

        with self.assertNumQueries(10):
            response = self.client.get(f"{url}?season={self.season.pk}")

        assert response.status_code == HTTPStatus.OK
        assert f'href="{self._season_url()}"' in response.content.decode()

    def test_the_delete_redirect_keeps_the_season(self):
        url = reverse(ROSTER_PLAYER_DELETE, kwargs={"pk": self.playerlist.pk})

        # the delete gate resolves the row and the caller's team, then redirects
        with self.assertNumQueries(6):
            response = self.client.get(f"{url}?season={self.season.pk}")

        assert response.status_code == HTTPStatus.FOUND
        # the season is a path segment on the action URLs now
        assert response.url == reverse(
            ROSTER_PLAYER_LEAVE,
            kwargs={"pk": self.playerlist.pk, "season_id": self.season.pk},
        )


class TestLeavePageSurvivesAnySeasonParameter(TestCase):
    """A junk ``?season=`` must degrade like the POST path, never 500.

    The cancel link reversed the raw query parameter, so
    ``?season=keine-saison`` raised ``NoReverseMatch`` — the regression this
    round fixes.
    """

    def setUp(self):
        pin_request_path_caches()
        self.team, self.playerlist, _, _ = DbSetupRoster.create_playerlist_for_team()
        self.season = Season(name="Saison 2025", slug="2025")
        self.season.save()
        user = DBSetup().create_new_user(self.team.name, is_staff=False)
        self.client.force_login(user)
        self.url = reverse(ROSTER_PLAYER_LEAVE, kwargs={"pk": self.playerlist.pk})

    def _season_url(self):
        return reverse(
            ROSTER_LIST_FOR_SEASON,
            kwargs={"pk": self.team.pk, "season_id": self.season.pk},
        )

    def _plain_url(self):
        return reverse(ROSTER_LIST, kwargs={"pk": self.team.pk})

    def _cancel_href(self, content):
        match = re.search(r'<a href="([^"]+)" class="btn btn-outline-danger', content)
        assert match is not None
        return match.group(1)

    def test_a_junk_season_parameter_still_renders_the_form(self):
        with self.assertNumQueries(8):
            response = self.client.get(f"{self.url}?season=keine-saison")

        assert response.status_code == HTTPStatus.OK
        assert self._cancel_href(response.content.decode()) == self._plain_url()

    def test_a_valid_season_parameter_is_the_cancel_target(self):
        with self.assertNumQueries(8):
            response = self.client.get(f"{self.url}?season={self.season.pk}")

        assert response.status_code == HTTPStatus.OK
        assert self._cancel_href(response.content.decode()) == self._season_url()

    def test_the_rows_own_season_is_the_cancel_target_without_a_parameter(self):
        self.playerlist.season = self.season
        self.playerlist.save(update_fields=["season"])

        with self.assertNumQueries(8):
            response = self.client.get(self.url)

        assert response.status_code == HTTPStatus.OK
        assert self._cancel_href(response.content.decode()) == self._season_url()

    def test_without_any_season_the_cancel_target_is_the_plain_roster(self):
        with self.assertNumQueries(8):
            response = self.client.get(self.url)

        assert response.status_code == HTTPStatus.OK
        assert self._cancel_href(response.content.decode()) == self._plain_url()


class TestEditPageLeaveEntryPoint(TestCase):
    """The edit page must offer "leave", never a delete action."""

    def setUp(self):
        pin_request_path_caches()

    def test_edit_page_links_to_leave_and_not_to_delete(self):
        team, playerlist, _, _ = DbSetupRoster.create_playerlist_for_team()
        user = DBSetup().create_new_user(team.name, is_staff=False)
        self.client.force_login(user)
        from roster.constants import ROSTER_PLAYER_UPDATE

        url = reverse(ROSTER_PLAYER_UPDATE, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(11):
            response = self.client.get(url)
        assert response.status_code == HTTPStatus.OK
        content = response.content.decode()
        assert reverse(ROSTER_PLAYER_LEAVE, kwargs={"pk": playerlist.pk}) in content
        assert (
            reverse(ROSTER_PLAYER_DELETE, kwargs={"pk": playerlist.pk}) not in content
        )
        assert "Austreten" in content
        assert "Löschen" not in content


class TestPlayerlistDeleteViewRedirects(TestCase):
    def setUp(self):
        pin_request_path_caches()

    def test_delete_url_redirects_to_leave_and_deletes_nothing(self):
        team, playerlist, _, _ = DbSetupRoster.create_playerlist_for_team()
        user = DBSetup().create_new_user(team.name, is_staff=False)
        self.client.force_login(user)
        url = reverse(ROSTER_PLAYER_DELETE, kwargs={"pk": playerlist.pk})
        # the delete gate resolves the row and the caller's team, then redirects
        with self.assertNumQueries(6):
            response = self.client.get(url)
        assert response.status_code == HTTPStatus.FOUND
        assert response.url == reverse(
            ROSTER_PLAYER_LEAVE, kwargs={"pk": playerlist.pk}
        )
        assert Playerlist.objects.filter(pk=playerlist.pk).exists()

    def test_delete_url_requires_login(self):
        team, playerlist, _, _ = DbSetupRoster.create_playerlist_for_team()
        url = reverse(ROSTER_PLAYER_DELETE, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(0):
            response = self.client.get(url)
        assert response.status_code == HTTPStatus.FOUND
        assert response.url.startswith(reverse("login"))
