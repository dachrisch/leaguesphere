"""Moodle team write-back settings, outcomes and token safety (#3242)."""

from unittest.mock import MagicMock, patch

from django.test import TestCase, override_settings

from officials.models import Official
from officials.service.moodle.moodle_api import MoodleApiException
from officials.service.moodle.team_writeback import (
    DISABLED,
    FAILED,
    SYNCED,
    UNLINKED,
    sync_team_to_moodle,
)
from officials.tests.setup_factories.db_setup_officials import DbSetupOfficials


class TeamWritebackTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.team = DbSetupOfficials().create_officials_and_team()
        cls.linked = Official.objects.create(
            first_name="Lina", last_name="Linked", team=cls.team, external_id="9001"
        )
        cls.unlinked = Official.objects.create(
            first_name="Uli", last_name="Unlinked", team=cls.team
        )

    def test_default_setting_is_off_and_does_not_call_moodle(self):
        with patch("officials.service.moodle.team_writeback.MoodleApi") as api_cls:
            with self.assertNumQueries(0):
                result = sync_team_to_moodle(self.linked)
        assert result.status == DISABLED
        api_cls.assert_not_called()

    @override_settings(MOODLE_TEAM_WRITEBACK_ENABLED=True)
    def test_unlinked_official_changes_locally_without_a_moodle_call(self):
        with patch("officials.service.moodle.team_writeback.MoodleApi") as api_cls:
            with self.assertNumQueries(0):
                result = sync_team_to_moodle(self.unlinked)
        assert result.status == UNLINKED
        api_cls.assert_not_called()

    @override_settings(MOODLE_TEAM_WRITEBACK_ENABLED=True)
    def test_linked_official_writes_teamname_and_teamid(self):
        api = MagicMock()
        with self.assertNumQueries(0):
            result = sync_team_to_moodle(self.linked, api=api)
        assert result.status == SYNCED
        assert result.error == ""
        api.update_user_team.assert_called_once_with(
            "9001", self.team.description, self.team.pk
        )

    @override_settings(
        MOODLE_TEAM_WRITEBACK_ENABLED=True,
        MOODLE_URL="https://offd.de",
        MOODLE_WSTOKEN="SECRET",
    )
    def test_moodle_exception_is_flagged_without_leaking_token_or_url(self):
        api = MagicMock()
        api.update_user_team.side_effect = MoodleApiException(
            "invalidtoken https://offd.de/?wstoken=SECRET"
        )
        with self.assertNumQueries(0):
            result = sync_team_to_moodle(self.linked, api=api)
        assert result.status == FAILED
        assert "invalidtoken" in result.error
        assert "SECRET" not in result.error
        assert "offd.de" not in result.error

    @override_settings(
        MOODLE_TEAM_WRITEBACK_ENABLED=True,
        MOODLE_WSTOKEN="",
        MOODLE_URL=None,
    )
    def test_empty_or_missing_secrets_do_not_corrupt_the_error(self):
        api = MagicMock()
        api.update_user_team.side_effect = MoodleApiException("invalidtoken")
        with self.assertNumQueries(0):
            result = sync_team_to_moodle(self.linked, api=api)
        assert result.error == "invalidtoken"
        assert "*" not in result.error

    @override_settings(MOODLE_TEAM_WRITEBACK_ENABLED=True, MOODLE_WSTOKEN="SECRET")
    def test_unexpected_exception_is_flagged_by_type_only(self):
        api = MagicMock()
        api.update_user_team.side_effect = RuntimeError("SECRET exploded")
        with self.assertNumQueries(0):
            result = sync_team_to_moodle(self.linked, api=api)
        assert result.status == FAILED
        assert result.error == "RuntimeError"
        assert "SECRET" not in result.error

    @override_settings(MOODLE_TEAM_WRITEBACK_ENABLED=True)
    def test_default_api_is_constructed_only_when_writing(self):
        with patch("officials.service.moodle.team_writeback.MoodleApi") as api_cls:
            api_cls.return_value.update_user_team.return_value = []
            with self.assertNumQueries(0):
                result = sync_team_to_moodle(self.linked)
        assert result.status == SYNCED
        api_cls.assert_called_once_with()
