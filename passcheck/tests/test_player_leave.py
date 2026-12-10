"""Soft leave + reactivation (plan Phase 1)."""

from datetime import date
from http import HTTPStatus

from django.test import TestCase
from django.urls import reverse

from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from passcheck.models import PlayerHistoryEntry, Playerlist, PlayerlistGameday
from passcheck.tests.setup_factories.db_setup_passcheck import DbSetupPasscheck
from passcheck.urls import (
    PASSCHECK_PLAYER_LEAVE,
    PASSCHECK_PLAYER_REACTIVATE,
    PASSCHECK_ROSTER_DELETE,
    PASSCHECK_ROSTER_LIST,
)


class TestPlayerlistLeaveView(TestCase):
    def setUp(self):
        pin_request_path_caches()

    def _setup(self):
        team, playerlist, _, _ = DbSetupPasscheck.create_playerlist_for_team()
        user = DBSetup().create_new_user(team.name, is_staff=False)
        self.client.force_login(user)
        return playerlist, team

    def test_leave_sets_left_on_and_reason_and_deletes_nothing(self):
        playerlist, team = self._setup()
        player_id = playerlist.player_id
        gameday_count = PlayerlistGameday.objects.filter(playerlist=playerlist).count()
        url = reverse(PASSCHECK_PLAYER_LEAVE, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(10):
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
        url = reverse(PASSCHECK_PLAYER_LEAVE, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(8):
            response = self.client.post(url, {})
        assert response.status_code == HTTPStatus.OK
        playerlist.refresh_from_db()
        assert playerlist.left_on is None
        assert playerlist.left_reason == ""
        assert PlayerHistoryEntry.objects.count() == 0

    def test_leave_get_renders_the_confirmation_form(self):
        playerlist, team = self._setup()
        url = reverse(PASSCHECK_PLAYER_LEAVE, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(8):
            response = self.client.get(url)
        assert response.status_code == HTTPStatus.OK
        assert b"Als ausgetreten markieren" in response.content

    def test_leave_denied_to_outsider(self):
        team, playerlist, _, _ = DbSetupPasscheck.create_playerlist_for_team()
        outsider = DBSetup().create_new_user("leave-outsider", is_staff=False)
        self.client.force_login(outsider)
        url = reverse(PASSCHECK_PLAYER_LEAVE, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(6):
            response = self.client.post(url, {"reason": "retired"})
        assert response.status_code == HTTPStatus.FORBIDDEN
        playerlist.refresh_from_db()
        assert playerlist.left_on is None
        assert PlayerHistoryEntry.objects.count() == 0

    def test_roster_shows_the_left_reason(self):
        playerlist, team = self._setup()
        leave_url = reverse(PASSCHECK_PLAYER_LEAVE, kwargs={"pk": playerlist.pk})
        self.client.post(leave_url, {"reason": "retired"})
        roster_url = reverse(PASSCHECK_ROSTER_LIST, kwargs={"pk": team.pk})
        with self.assertNumQueries(9):
            response = self.client.get(roster_url)
        assert response.status_code == HTTPStatus.OK
        assert "Hat aufgehört zu spielen".encode() in response.content


class TestPlayerlistReactivateView(TestCase):
    def setUp(self):
        pin_request_path_caches()

    def _setup(self):
        team, playerlist, _, _ = DbSetupPasscheck.create_playerlist_for_team()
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
        url = reverse(PASSCHECK_PLAYER_REACTIVATE, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(10):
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

    def test_reactivate_rejects_get(self):
        playerlist, team = self._setup()
        url = reverse(PASSCHECK_PLAYER_REACTIVATE, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(5):
            response = self.client.get(url)
        assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED


class TestPlayerlistDeleteViewRedirects(TestCase):
    def setUp(self):
        pin_request_path_caches()

    def test_delete_url_redirects_to_leave_and_deletes_nothing(self):
        team, playerlist, _, _ = DbSetupPasscheck.create_playerlist_for_team()
        user = DBSetup().create_new_user(team.name, is_staff=False)
        self.client.force_login(user)
        url = reverse(PASSCHECK_ROSTER_DELETE, kwargs={"pk": playerlist.pk})
        with self.assertNumQueries(1):
            response = self.client.get(url)
        assert response.status_code == HTTPStatus.FOUND
        assert response.url == reverse(
            PASSCHECK_PLAYER_LEAVE, kwargs={"pk": playerlist.pk}
        )
        assert Playerlist.objects.filter(pk=playerlist.pk).exists()
