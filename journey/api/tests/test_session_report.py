import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from knox.models import AuthToken
from rest_framework.test import APITestCase

from gamedays.models import Season
from gamedays.tests.setup_factories.factories import TeamFactory
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from journey.models import Journey, JourneyEvent
from journey.api.session_report import build_session_report, categorize_event
from roster.models import HISTORY_ACTIONS, PlayerHistoryEntry, Playerlist
from roster.service.history_service import RosterHistoryService
from roster.tests.setup_factories.factories_roster import PlayerFactory

User = get_user_model()


def _set_event_time(event, when):
    """Backdate a JourneyEvent's created_at (bypasses auto_now_add)."""
    JourneyEvent.objects.filter(id=event.id).update(created_at=when)


class CategorizeEventTests(TestCase):
    """Event names must map to the journey phase categories used by the report."""

    def test_known_event_categories(self):
        with self.assertNumQueries(0):
            self.assertEqual(categorize_event("gameday_designer_opened"), "discover")
            self.assertEqual(categorize_event("template_library_opened"), "discover")
            self.assertEqual(categorize_event("gameday_created"), "create")
            self.assertEqual(categorize_event("import_executed"), "create")
            self.assertEqual(categorize_event("export_executed"), "create")
            self.assertEqual(categorize_event("officials_group_added"), "create")
            self.assertEqual(categorize_event("template_saved"), "create")
            self.assertEqual(categorize_event("template_used"), "create")
            self.assertEqual(categorize_event("gameday_migration_previewed"), "create")
            self.assertEqual(categorize_event("gameday_migrated"), "create")
            self.assertEqual(categorize_event("gameday_edited"), "edit")
            self.assertEqual(categorize_event("game_started"), "live")
            self.assertEqual(categorize_event("possession_recorded"), "live")
            self.assertEqual(categorize_event("game_event_recorded"), "live")
            self.assertEqual(categorize_event("halftime_recorded"), "live")
            self.assertEqual(categorize_event("second_half_started"), "live")
            self.assertEqual(categorize_event("captain_confirmed"), "live")
            self.assertEqual(categorize_event("game_completed"), "live")
            self.assertEqual(categorize_event("gameday_published"), "publish")

    def test_unknown_event_defaults_to_other(self):
        with self.assertNumQueries(0):
            self.assertEqual(categorize_event("some_future_event"), "other")
            self.assertEqual(categorize_event(""), "other")


class SessionReportServiceTests(TestCase):
    """Unit tests for the session report builder."""

    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pass")
        self.other = User.objects.create_user(username="bob", password="pass")

    def _make_session(self, user, started_at, events):
        """Create a Journey backdated to started_at with the given (name, metadata) events."""
        journey = Journey.objects.create(user=user)
        Journey.objects.filter(id=journey.id).update(started_at=started_at)
        for index, (name, metadata) in enumerate(events):
            event = JourneyEvent.objects.create(
                journey=journey, event_name=name, metadata=metadata
            )
            _set_event_time(event, started_at + timedelta(seconds=index + 1))
        return journey

    def test_reconstructs_ordered_events_per_session(self):
        start = timezone.now() - timedelta(hours=1)
        self._make_session(
            self.user,
            start,
            [
                ("gameday_designer_opened", {"gameday_id": "1"}),
                ("gameday_created", {"gameday_id": "1"}),
                ("gameday_published", {"gameday_id": "1"}),
            ],
        )

        with self.assertNumQueries(3):
            report = build_session_report(days=7)
        self.assertEqual(report["summary"]["n_sessions"], 1)
        session = report["sessions"][0]
        self.assertEqual(session["user"], "alice")
        self.assertEqual(session["event_count"], 3)
        self.assertEqual(
            [e["name"] for e in session["events"]],
            [
                "gameday_designer_opened",
                "gameday_created",
                "gameday_published",
            ],
        )
        self.assertEqual(
            session["cat_counts"], {"discover": 1, "create": 1, "publish": 1}
        )
        self.assertTrue(session["ongoing"])
        self.assertIsNone(session["ended_at"])
        self.assertEqual(session["events"][0]["meta"], {"gameday_id": "1"})

    def test_summary_totals_and_top_events(self):
        start = timezone.now() - timedelta(hours=2)
        self._make_session(
            self.user,
            start,
            [
                ("gameday_designer_opened", {}),
                ("gameday_created", {}),
                ("gameday_edited", {}),
            ],
        )
        self._make_session(
            self.other,
            start,
            [
                ("gameday_designer_opened", {}),
                ("gameday_designer_opened", {}),
                ("game_completed", {}),
            ],
        )

        with self.assertNumQueries(3):
            report = build_session_report(days=7)
        summary = report["summary"]
        self.assertEqual(summary["n_sessions"], 2)
        self.assertEqual(summary["n_users"], 2)
        self.assertEqual(summary["n_events"], 6)
        self.assertEqual(summary["users"], ["alice", "bob"])
        self.assertEqual(summary["top_events"][0], ["gameday_designer_opened", 3])

    def test_days_window_filters_older_sessions(self):
        self._make_session(
            self.user,
            timezone.now() - timedelta(days=2),
            [
                ("gameday_designer_opened", {}),
            ],
        )
        self._make_session(
            self.user,
            timezone.now() - timedelta(days=30),
            [
                ("gameday_designer_opened", {}),
            ],
        )

        with self.assertNumQueries(3):
            report = build_session_report(days=7)
        self.assertEqual(report["summary"]["n_sessions"], 1)
        self.assertEqual(report["summary"]["n_events"], 1)

    def test_duration_uses_ended_at_for_closed_sessions(self):
        start = timezone.now() - timedelta(minutes=10)
        journey = self._make_session(
            self.user,
            start,
            [
                ("gameday_designer_opened", {}),
            ],
        )
        ended = start + timedelta(minutes=5)
        Journey.objects.filter(id=journey.id).update(ended_at=ended)

        with self.assertNumQueries(3):
            report = build_session_report(days=7)
        session = report["sessions"][0]
        self.assertFalse(session["ongoing"])
        self.assertEqual(session["ended_at"], ended.strftime("%Y-%m-%d %H:%M:%S"))
        self.assertEqual(session["duration_s"], 300)

    def test_sessions_sorted_newest_first(self):
        older = timezone.now() - timedelta(days=3)
        newer = timezone.now() - timedelta(hours=1)
        self._make_session(self.user, older, [("gameday_designer_opened", {})])
        self._make_session(self.user, newer, [("gameday_designer_opened", {})])

        with self.assertNumQueries(3):
            report = build_session_report(days=7)
        self.assertEqual(len(report["sessions"]), 2)
        self.assertEqual(
            report["sessions"][0]["started_at"], report["summary"]["date_max"]
        )
        self.assertEqual(
            report["sessions"][1]["started_at"], report["summary"]["date_min"]
        )

    def test_empty_report(self):
        with self.assertNumQueries(2):
            report = build_session_report(days=7)
        self.assertEqual(report["sessions"], [])
        self.assertEqual(report["summary"]["n_sessions"], 0)
        self.assertEqual(report["summary"]["n_users"], 0)
        self.assertEqual(report["summary"]["top_events"], [])
        self.assertIsNone(report["summary"]["date_min"])


class RosterSessionReportTests(TestCase):
    _UNSET = object()

    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pass")
        self.other = User.objects.create_user(username="bob", password="pass")
        self.team = TeamFactory(name="Session Team", description="Session Team")
        self.season = Season.objects.create(name="2026")
        self.player = PlayerFactory(pass_number="987654")
        self.row = Playerlist.objects.create(
            team=self.team,
            player=self.player,
            jersey_number=1,
            season=self.season,
        )

    def _history(self, action, *, actor=_UNSET, at=None, note="secret-note"):
        entry = RosterHistoryService.record(
            actor=self.user if actor is self._UNSET else actor,
            action=action,
            player=self.player,
            playerlist=self.row,
            changes={"pass_number": {"old": "987654", "new": "111111"}},
            note=note,
        )
        if at is not None:
            PlayerHistoryEntry.objects.filter(pk=entry.pk).update(created_at=at)
        return entry

    def test_all_history_actions_have_roster_category(self):
        with self.assertNumQueries(0):
            for action, _label in HISTORY_ACTIONS:
                self.assertEqual(categorize_event(f"roster_{action}"), "roster")

    def test_roster_history_merges_into_overlapping_session(self):
        start = timezone.now() - timedelta(hours=2)
        journey = Journey.objects.create(user=self.user)
        Journey.objects.filter(pk=journey.pk).update(started_at=start)
        event = JourneyEvent.objects.create(
            journey=journey, event_name="gameday_created"
        )
        _set_event_time(event, start + timedelta(seconds=1))
        self._history("updated", at=timezone.now() - timedelta(hours=1))

        with self.assertNumQueries(3):
            report = build_session_report(days=7)

        self.assertEqual(report["summary"]["n_sessions"], 1)
        session = report["sessions"][0]
        self.assertEqual(session["id"], journey.pk)
        self.assertEqual(
            [event["name"] for event in session["events"]],
            ["gameday_created", "roster_updated"],
        )
        self.assertEqual(session["cat_counts"], {"create": 1, "roster": 1})
        roster_event = session["events"][1]
        self.assertEqual(roster_event["category"], "roster")
        self.assertEqual(
            roster_event["meta"],
            {
                "team_id": self.team.pk,
                "season_id": self.season.pk,
                "player_id": self.player.pk,
            },
        )
        body = json.dumps(report)
        self.assertNotIn("secret-note", body)
        self.assertNotIn("987654", body)
        self.assertNotIn("111111", body)

    def test_roster_history_without_journey_builds_synthetic_session(self):
        # Anchor both entries to the same local day so the test does not
        # split the synthetic day session when the suite runs past midnight.
        midday = timezone.localtime(timezone.now()).replace(
            hour=12, minute=0, second=0, microsecond=0
        ) - timedelta(days=1)
        first = self._history(
            "created",
            actor=self.other,
            at=midday - timedelta(hours=1),
        )
        second = self._history(
            "left",
            actor=self.other,
            at=midday,
        )

        with self.assertNumQueries(2):
            report = build_session_report(days=7)

        self.assertEqual(len(report["sessions"]), 1)
        session = report["sessions"][0]
        self.assertEqual(session["id"], -min(first.pk, second.pk))
        self.assertEqual(session["user"], "bob")
        self.assertFalse(session["ongoing"])
        self.assertEqual(session["duration_s"], 3600)
        self.assertEqual(session["event_count"], 2)
        self.assertEqual(session["cat_counts"], {"roster": 2})
        self.assertEqual(
            [event["name"] for event in session["events"]],
            ["roster_created", "roster_left"],
        )
        for event in session["events"]:
            self.assertEqual(set(event["meta"]), {"team_id", "season_id", "player_id"})

    def test_outside_window_and_actorless_history_are_ignored(self):
        self._history(
            "created",
            actor=self.other,
            at=timezone.now() - timedelta(days=10),
        )
        self._history("created", actor=None, at=timezone.now())

        with self.assertNumQueries(2):
            report = build_session_report(days=7)

        self.assertEqual(report["sessions"], [])
        self.assertEqual(report["summary"]["n_events"], 0)


class SessionReportAPITests(APITestCase):
    """Tests for the /api/journey/journeys/sessions/ endpoint."""

    def setUp(self):
        self.staff = User.objects.create_user(
            username="staff", password="pass", is_staff=True
        )
        self.regular = User.objects.create_user(username="regular", password="pass")
        self.staff_token = AuthToken.objects.create(self.staff)[1]
        self.regular_token = AuthToken.objects.create(self.regular)[1]

        journey = Journey.objects.create(user=self.regular)
        JourneyEvent.objects.create(
            journey=journey, event_name="gameday_designer_opened"
        )
        JourneyEvent.objects.create(journey=journey, event_name="gameday_created")
        pin_request_path_caches()

    def test_access_denied_for_regular_user(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.regular_token}")
        with self.assertNumQueries(3):
            response = self.client.get("/api/journey/journeys/sessions/")
        self.assertEqual(response.status_code, 403)

    def test_access_granted_for_staff_user(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.staff_token}")
        with self.assertNumQueries(6):
            response = self.client.get("/api/journey/journeys/sessions/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["summary"]["n_sessions"], 1)
        self.assertEqual(data["summary"]["n_users"], 1)
        self.assertEqual(data["summary"]["n_events"], 2)
        session = data["sessions"][0]
        self.assertEqual(session["user"], "regular")
        self.assertEqual(
            {e["category"] for e in session["events"]}, {"discover", "create"}
        )

    def test_days_parameter(self):
        old_journey = Journey.objects.create(user=self.regular)
        Journey.objects.filter(id=old_journey.id).update(
            started_at=timezone.now() - timedelta(days=14)
        )
        JourneyEvent.objects.create(
            journey=old_journey, event_name="gameday_designer_opened"
        )

        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.staff_token}")

        with self.assertNumQueries(6):
            response = self.client.get("/api/journey/journeys/sessions/?days=7")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["summary"]["n_sessions"], 1)

        with self.assertNumQueries(6):
            response = self.client.get("/api/journey/journeys/sessions/?days=30")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["summary"]["n_sessions"], 2)

    def test_invalid_days_falls_back_to_seven(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {self.staff_token}")
        with self.assertNumQueries(6):
            response = self.client.get("/api/journey/journeys/sessions/?days=abc")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["summary"]["n_sessions"], 1)
