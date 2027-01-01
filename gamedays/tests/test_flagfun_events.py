"""Flag & Fun analytics metadata sanitizer and best-effort event recording (#3134)."""

from datetime import date, datetime, timezone as dt_timezone
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase

from gamedays.models import FlagFunEvent
from gamedays.service.flagfun_events import (
    ACTION_CREATED,
    ALLOWED_REASONS,
    MAX_COUNT,
    NAME_KIND_NEW,
    OUTCOME_SUCCESS,
    REASON_INVALID_INPUT,
    REASON_NOT_ALLOWED,
    ROLE_TEAM,
    build_metadata,
    record_event,
    sanitize_metadata,
)


class SanitizeMetadataTest(SimpleTestCase):
    def test_non_dict_is_empty(self):
        for value in (None, [], "text", 3):
            with self.subTest(value=value):
                assert sanitize_metadata(value) == {}

    def test_keeps_only_whitelisted_numeric_bool_and_enum_values(self):
        cleaned = sanitize_metadata(
            {
                "association_id": 5,
                "team_id": 9,
                "is_international": True,
                "additional_teams_total": 4,
                "additional_teams_known": 2,
                "additional_teams_free_text": 2,
                "additional_referees_total": 3,
                "additional_referees_known": 1,
                "additional_referees_free_text": 2,
                "lead_days": -12,
                "name_kind": NAME_KIND_NEW,
                "actor_role": ROLE_TEAM,
                "changed_fields": ["tournament_name", "comment", "comment"],
            }
        )
        assert cleaned == {
            "association_id": 5,
            "team_id": 9,
            "is_international": True,
            "additional_teams_total": 4,
            "additional_teams_known": 2,
            "additional_teams_free_text": 2,
            "additional_referees_total": 3,
            "additional_referees_known": 1,
            "additional_referees_free_text": 2,
            "lead_days": -12,
            "name_kind": NAME_KIND_NEW,
            "actor_role": ROLE_TEAM,
            "changed_fields": ["comment", "tournament_name"],
        }
        tuple_fields = sanitize_metadata({"changed_fields": ("date_from", "comment")})
        assert tuple_fields == {"changed_fields": ["comment", "date_from"]}
        assert sanitize_metadata({"changed_fields": []}) == {"changed_fields": []}

    def test_rejects_names_comments_tokens_and_bad_types(self):
        cleaned = sanitize_metadata(
            {
                "comment": "Secret comment",
                "tournament_name": "Secret name",
                "name": "Someone",
                "token": "abc",
                "association_id": 0,
                "team_id": 10**13,
                "additional_teams_total": MAX_COUNT + 1,
                "additional_teams_known": -1,
                "additional_teams_free_text": "3",
                "additional_referees_total": True,
                "additional_referees_known": 1.5,
                "additional_referees_free_text": MAX_COUNT,
                "lead_days": 40000,
                "is_international": 1,
                "name_kind": "made_up",
                "actor_role": 7,
                "changed_fields": "tournament_name",
            }
        )
        assert cleaned == {"additional_referees_free_text": MAX_COUNT}
        assert (
            sanitize_metadata({"changed_fields": ["tournament_name", "arbitrary"]})
            == {}
        )
        assert sanitize_metadata({"changed_fields": ["tournament_name", 3]}) == {}
        assert sanitize_metadata({"lead_days": 36500}) == {"lead_days": 36500}
        assert sanitize_metadata({"is_international": False}) == {
            "is_international": False
        }


class BuildMetadataTest(SimpleTestCase):
    def test_metadata_counts_known_and_free_text_without_names(self):
        registration = SimpleNamespace(
            association_id=11,
            team_id=22,
            is_international=True,
            date_from=date(2026, 5, 1),
            created_at=datetime(2026, 4, 1, 12, tzinfo=dt_timezone.utc),
            additional_teams=SimpleNamespace(
                all=lambda: [
                    SimpleNamespace(team_id=5, name=""),
                    SimpleNamespace(team_id=None, name="Guest"),
                ]
            ),
            additional_referees=SimpleNamespace(
                all=lambda: [
                    SimpleNamespace(official_id=7, name="Snapshot"),
                    SimpleNamespace(official_id=None, name="Referee"),
                ]
            ),
        )
        metadata = build_metadata(
            registration,
            actor_role=ROLE_TEAM,
            name_kind=NAME_KIND_NEW,
        )
        assert metadata == {
            "association_id": 11,
            "team_id": 22,
            "is_international": True,
            "additional_teams_total": 2,
            "additional_teams_known": 1,
            "additional_teams_free_text": 1,
            "additional_referees_total": 2,
            "additional_referees_known": 1,
            "additional_referees_free_text": 1,
            "lead_days": 30,
            "name_kind": NAME_KIND_NEW,
            "actor_role": ROLE_TEAM,
        }
        assert "comment" not in metadata
        assert "tournament_name" not in metadata
        assert "Guest" not in str(metadata)


class RecordEventTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("event-user")

    def test_allowed_reason_and_sanitized_metadata_are_stored(self):
        with self.assertNumQueries(1):
            event = record_event(
                actor_user=self.user,
                action=ACTION_CREATED,
                reason=REASON_INVALID_INPUT,
                metadata={
                    "team_id": 4,
                    "comment": "never stored",
                    "name_kind": NAME_KIND_NEW,
                },
            )
        assert event.pk is not None
        assert event.actor_user_id == self.user.pk
        assert event.action == ACTION_CREATED
        assert event.outcome == OUTCOME_SUCCESS
        assert event.reason == REASON_INVALID_INPUT
        assert event.metadata == {"team_id": 4, "name_kind": NAME_KIND_NEW}
        assert REASON_NOT_ALLOWED in ALLOWED_REASONS

    def test_unknown_reason_is_blanked_and_defaults_apply(self):
        with self.assertNumQueries(1):
            event = record_event(
                action=FlagFunEvent.ACTION_EDITED,
                reason="arbitrary-reason",
            )
        assert event.reason == ""
        assert event.outcome == FlagFunEvent.OUTCOME_SUCCESS
        assert event.metadata == {}
        assert event.actor_user is None

    def test_insert_failure_logs_warning_and_returns_none(self):
        with patch.object(
            FlagFunEvent.objects,
            "create",
            side_effect=RuntimeError("database offline"),
        ):
            with self.assertNumQueries(0):
                with self.assertLogs(
                    "gamedays.service.flagfun_events", level="WARNING"
                ) as logs:
                    result = record_event(
                        actor_user=self.user,
                        action=FlagFunEvent.ACTION_WITHDRAWN,
                    )
        assert result is None
        assert any("RuntimeError" in line for line in logs.output)
