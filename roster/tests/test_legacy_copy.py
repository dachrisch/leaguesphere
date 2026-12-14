"""The unit-level parts of the expand-phase copier (no database)."""

from django.test import SimpleTestCase

from roster.legacy_copy import LEGACY_APP, row_for, source_model, timestamp_fields
from roster.models import Player, PlayerlistTransfer


class TestSourceModel(SimpleTestCase):
    def test_a_model_passcheck_does_not_have_is_none(self):
        def get_model(app_label, name):
            raise LookupError(f"{app_label}.{name} does not exist")

        assert source_model(get_model, "PlayerHistoryEntry") is None

    def test_an_existing_model_is_returned_unchanged(self):
        def get_model(app_label, name):
            assert app_label == LEGACY_APP
            return "the-model"

        assert source_model(get_model, "Player") == "the-model"


class TestRowFor(SimpleTestCase):
    def test_only_the_target_fields_survive(self):
        row = {
            "id": 7,
            "person_id": 11,
            "pass_number": "1000001",
            "sideline_role_id": None,
        }
        assert row_for(Player, row) == {
            "id": 7,
            "person_id": 11,
            "pass_number": "1000001",
        }

    def test_foreign_keys_arrive_as_attnames(self):
        row = {"id": 1, "current_team_id": 5, "new_team_id": 6, "status": "pending"}
        assert row_for(PlayerlistTransfer, row) == row


class TestTimestampFields(SimpleTestCase):
    def test_auto_now_add_fields_are_restored_after_the_insert(self):
        assert timestamp_fields(PlayerlistTransfer) == ["created_at"]

    def test_a_model_without_timestamps_needs_no_restore(self):
        assert timestamp_fields(Player) == []
