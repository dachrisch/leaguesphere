"""Public deploy gate endpoint (``GET /api/deploy-gate/``).

CircleCI's ``auto_approve_hold_production`` job reads it to decide whether a
production deploy may be auto-approved. The semantics mirror the jq logic the
job ran against the (now signed-in) game-progress feed: active games are games
on today's (Europe/Berlin) gamedays that are neither finished nor planned;
upcoming games start (gameday date + scheduled, Berlin wall clock) within the
next four hours.
"""

from datetime import date, datetime, timezone as dt_timezone
from unittest import mock
from zoneinfo import ZoneInfo

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from gamedays.models import Gameday, Gameinfo
from gamedays.service.deploy_gate import (
    DEPLOY_GATE_WINDOW_HOURS,
    deploy_gate_counts,
)
from gamedays.service.wrapper.gameinfo_wrapper import (
    STATUS_FIRST_HALF,
    STATUS_HALFTIME,
)
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
)

BERLIN = ZoneInfo("Europe/Berlin")
URL = "/api/deploy-gate/"


def berlin(year, month, day, hour, minute=0, second=0):
    return datetime(year, month, day, hour, minute, second, tzinfo=BERLIN)


def game(on: date, scheduled: str, game_status: str, **gameday_kwargs):
    gameday = GamedayFactory(date=on, **gameday_kwargs)
    return GameinfoFactory(gameday=gameday, scheduled=scheduled, status=game_status)


class DeployGateCountsTest(APITestCase):
    """The counting rule, with ``now`` injected."""

    NOW = berlin(2026, 6, 13, 12, 0)

    def counts(self, now=None):
        return deploy_gate_counts(now=now or self.NOW)

    def test_empty_database_counts_nothing(self):
        with self.assertNumQueries(1):
            result = self.counts()
        assert result["active_games"] == 0
        assert result["upcoming_games"] == 0
        assert result["window_hours"] == DEPLOY_GATE_WINDOW_HOURS == 4

    def test_in_progress_game_today_is_active(self):
        game(date(2026, 6, 13), "09:00", Gameinfo.STATUS_IN_PROGRESS)
        game(date(2026, 6, 13), "09:00", STATUS_HALFTIME)
        with self.assertNumQueries(1):
            result = self.counts()
        assert result["active_games"] == 2

    def test_finished_and_planned_games_today_are_not_active(self):
        game(date(2026, 6, 13), "09:00", Gameinfo.STATUS_COMPLETED)
        game(date(2026, 6, 13), "08:00", Gameinfo.STATUS_PUBLISHED)
        with self.assertNumQueries(1):
            result = self.counts()
        assert result["active_games"] == 0

    def test_stale_in_progress_game_on_past_gameday_is_ignored(self):
        game(date(2026, 6, 12), "10:00", STATUS_HALFTIME)
        with self.assertNumQueries(1):
            result = self.counts()
        assert result["active_games"] == 0

    def test_in_progress_game_on_future_gameday_is_not_active(self):
        game(date(2026, 6, 14), "10:00", Gameinfo.STATUS_IN_PROGRESS)
        with self.assertNumQueries(1):
            result = self.counts()
        assert result["active_games"] == 0

    def test_draft_gamedays_are_included(self):
        # Fail safe: a false "busy" only costs a manual approval.
        game(
            date(2026, 6, 13),
            "09:00",
            Gameinfo.STATUS_IN_PROGRESS,
            status=Gameday.STATUS_DRAFT,
        )
        game(
            date(2026, 6, 13),
            "13:00",
            Gameinfo.STATUS_PUBLISHED,
            status=Gameday.STATUS_DRAFT,
        )
        with self.assertNumQueries(1):
            result = self.counts()
        assert result["active_games"] == 1
        assert result["upcoming_games"] == 1

    def test_upcoming_window_bounds_are_inclusive(self):
        game(date(2026, 6, 13), "12:00", Gameinfo.STATUS_PUBLISHED)
        game(date(2026, 6, 13), "16:00", Gameinfo.STATUS_PUBLISHED)
        with self.assertNumQueries(1):
            result = self.counts()
        assert result["upcoming_games"] == 2

    def test_games_outside_window_are_not_upcoming(self):
        game(date(2026, 6, 13), "11:59", Gameinfo.STATUS_PUBLISHED)
        game(date(2026, 6, 13), "16:01", Gameinfo.STATUS_PUBLISHED)
        game(date(2026, 6, 14), "12:30", Gameinfo.STATUS_PUBLISHED)
        game(date(2026, 6, 12), "13:00", Gameinfo.STATUS_PUBLISHED)
        with self.assertNumQueries(1):
            result = self.counts()
        assert result["upcoming_games"] == 0

    def test_upcoming_counts_any_status(self):
        # The jq rule looked at `scheduled` only, whatever the status.
        game(date(2026, 6, 13), "13:00", Gameinfo.STATUS_COMPLETED)
        with self.assertNumQueries(1):
            result = self.counts()
        assert result["upcoming_games"] == 1

    def test_sub_second_now_still_counts_game_at_this_second(self):
        game(date(2026, 6, 13), "12:00", Gameinfo.STATUS_PUBLISHED)
        now = self.NOW.replace(microsecond=500_000)
        with self.assertNumQueries(1):
            result = self.counts(now)
        assert result["upcoming_games"] == 1

    def test_window_across_midnight_berlin(self):
        now = berlin(2026, 6, 13, 22, 30)
        game(date(2026, 6, 13), "23:00", Gameinfo.STATUS_PUBLISHED)
        game(date(2026, 6, 13), "22:00", Gameinfo.STATUS_PUBLISHED)
        game(date(2026, 6, 14), "02:30", Gameinfo.STATUS_PUBLISHED)
        game(date(2026, 6, 14), "02:31", Gameinfo.STATUS_PUBLISHED)
        game(date(2026, 6, 14), "01:00", Gameinfo.STATUS_IN_PROGRESS)
        with self.assertNumQueries(1):
            result = self.counts(now)
        assert result["upcoming_games"] == 3
        # tomorrow's game is not "active today", even though it is in the window
        assert result["active_games"] == 0

    def test_utc_now_is_read_in_berlin(self):
        # 23:30 UTC on 12 June is 01:30 on 13 June in Berlin (CEST).
        now = datetime(2026, 6, 12, 23, 30, tzinfo=dt_timezone.utc)
        game(date(2026, 6, 13), "05:30", Gameinfo.STATUS_PUBLISHED)
        game(date(2026, 6, 13), "00:30", STATUS_FIRST_HALF)
        game(date(2026, 6, 12), "23:45", Gameinfo.STATUS_PUBLISHED)
        with self.assertNumQueries(1):
            result = self.counts(now)
        assert result["upcoming_games"] == 1
        assert result["active_games"] == 1
        assert result["checked_at"] == "2026-06-13T01:30:00+02:00"

    def test_window_is_four_real_hours_across_dst_change(self):
        # 29 March 2026: clocks jump 02:00 -> 03:00 in Berlin. Four real
        # hours after 00:30 is 05:30 local, not 04:30.
        now = berlin(2026, 3, 29, 0, 30)
        game(date(2026, 3, 29), "05:30", Gameinfo.STATUS_PUBLISHED)
        game(date(2026, 3, 29), "05:31", Gameinfo.STATUS_PUBLISHED)
        with self.assertNumQueries(1):
            result = self.counts(now)
        assert result["upcoming_games"] == 1

    def test_query_count_does_not_grow_with_games(self):
        for hour in range(8, 20):
            game(date(2026, 6, 13), f"{hour:02d}:00", Gameinfo.STATUS_IN_PROGRESS)
        with self.assertNumQueries(1):
            result = self.counts()
        assert result["active_games"] == 12
        assert result["upcoming_games"] == 5


class DeployGateAPITest(APITestCase):
    """The public endpoint around the counting rule."""

    NOW_UTC = datetime(2026, 6, 13, 10, 0, tzinfo=dt_timezone.utc)  # 12:00 Berlin

    def setUp(self):
        # Warm the middleware's per-process caches (connection check, site
        # configuration) so the assertions below count only this view.
        self.client.options(URL)

    def request(self, method="get"):
        with mock.patch("django.utils.timezone.now", return_value=self.NOW_UTC):
            return getattr(self.client, method)(URL)

    def test_route_name_resolves(self):
        with self.assertNumQueries(0):
            assert reverse("api-deploy-gate") == URL

    def test_anonymous_get_returns_counts(self):
        with mock.patch("django.utils.timezone.now", return_value=self.NOW_UTC):
            game(date(2026, 6, 13), "09:00", Gameinfo.STATUS_IN_PROGRESS)
            game(date(2026, 6, 13), "14:00", Gameinfo.STATUS_PUBLISHED)
        with self.assertNumQueries(1):
            response = self.request()
        assert response.status_code == status.HTTP_200_OK
        assert response.json() == {
            "active_games": 1,
            "upcoming_games": 1,
            "window_hours": 4,
            "checked_at": "2026-06-13T12:00:00+02:00",
        }

    def test_response_is_not_cached(self):
        with self.assertNumQueries(1):
            response = self.request()
        assert "no-store" in response["Cache-Control"]

    def test_payload_contains_no_names(self):
        with mock.patch("django.utils.timezone.now", return_value=self.NOW_UTC):
            gameinfo = game(
                date(2026, 6, 13),
                "09:00",
                Gameinfo.STATUS_IN_PROGRESS,
                name="Secret Gameday Name",
            )
        with self.assertNumQueries(1):
            response = self.request()
        body = response.content.decode()
        assert set(response.json()) == {
            "active_games",
            "upcoming_games",
            "window_hours",
            "checked_at",
        }
        assert "Secret Gameday Name" not in body
        assert gameinfo.officials.name not in body
        assert gameinfo.gameday.league.name not in body

    def test_post_is_rejected(self):
        with self.assertNumQueries(0):
            response = self.request("post")
        assert response.status_code == status.HTTP_405_METHOD_NOT_ALLOWED

    def test_put_and_delete_are_rejected(self):
        for method in ("put", "patch", "delete"):
            with self.assertNumQueries(0):
                response = self.request(method)
            assert response.status_code == status.HTTP_405_METHOD_NOT_ALLOWED
