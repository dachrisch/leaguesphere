"""Moodle alias resolution and rename write-back for team leave/rename (#3266)."""

from datetime import date, timedelta
from unittest.mock import MagicMock, patch

from django.test import TestCase, override_settings
from django.utils import timezone

from gamedays.models import Team, TeamNameHistory
from gamedays.tests.setup_factories.factories import TeamFactory
from officials.models import Official
from officials.service.gamedays_hooks import sync_team_rename
from officials.service.moodle.moodle_api import ApiUserInfo, MoodleApiException
from officials.service.moodle.moodle_service import MoodleService
from officials.service.moodle.team_writeback import (
    DISABLED,
    FAILED,
    SYNCED,
    UNLINKED,
    sync_team_to_moodle,
)
from officials.tests.setup_factories.db_setup_officials import DbSetupOfficials


def _user_info(team_name, team_id=None):
    return ApiUserInfo(
        {
            "id": 9101,
            "firstname": "Lina",
            "lastname": "Linked",
            "customfields": [
                {"shortname": "teamname", "value": team_name},
                {"shortname": "teamid", "value": team_id or -1},
                {"shortname": "Landesverband", "value": "Nein"},
            ],
            "roles": [{"roleid": 5}],
        }
    )


class TeamAliasMoodleTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.team = DbSetupOfficials().create_officials_and_team()
        cls.old_description = cls.team.description
        TeamNameHistory.objects.create(
            team=cls.team,
            description=cls.old_description,
            name=cls.team.name,
            valid_until=timezone.localdate(),
        )
        cls.team.description = "Renamed Team"
        cls.team.name = "Renamed Team"
        cls.team.save()

    # query-assertion-exempt: resolution contract
    def test_moodle_matches_new_and_old_alias_both_directions(self):
        service = MoodleService()
        for label in ("Renamed Team", self.old_description):
            official = service.create_new_or_update_existing_official(
                _user_info(label, self.team.pk)
            )
            assert official.team_id == self.team.pk

    # query-assertion-exempt: resolution contract
    def test_moodle_missing_team_still_raises_does_not_exist(self):
        service = MoodleService()
        with self.assertRaises(Team.DoesNotExist):
            service.create_new_or_update_existing_official(
                _user_info("Unknown Team", -1)
            )

    @override_settings(MOODLE_TEAM_WRITEBACK_ENABLED=True)
    # query-assertion-exempt: write-back outcome
    def test_old_alias_in_moodle_is_corrected_by_writeback_when_enabled(self):
        service = MoodleService()
        api = MagicMock()
        service.moodle_api = api
        with patch(
            "officials.service.moodle.moodle_service.sync_team_to_moodle",
            wraps=sync_team_to_moodle,
        ) as sync:
            official = service.create_new_or_update_existing_official(
                _user_info(self.old_description, -1)
            )
        assert official.team_id == self.team.pk
        sync.assert_called_once()
        api.update_user_team.assert_called_once_with(
            "9101", "Renamed Team", self.team.pk
        )

    @override_settings(MOODLE_TEAM_WRITEBACK_ENABLED=False)
    # query-assertion-exempt: write-back outcome
    def test_old_alias_is_flagged_when_writeback_disabled(self):
        service = MoodleService()
        with self.assertNumQueries(3):
            service.create_new_or_update_existing_official(
                _user_info(self.old_description, -1)
            )
        issues = service._thread_local.team_writeback_issues
        assert issues[0]["status"] == DISABLED


class TeamRenameSyncHookTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.team = TeamFactory(name="Sync Team", description="Sync Team")
        cls.linked = Official.objects.create(
            first_name="Lina", last_name="Linked", team=cls.team, external_id="9001"
        )
        cls.unlinked = Official.objects.create(
            first_name="Uli", last_name="Unlinked", team=cls.team
        )

    @override_settings(MOODLE_TEAM_WRITEBACK_ENABLED=True)
    # query-assertion-exempt: hook outcome
    def test_hook_writes_linked_and_flags_unlinked(self):
        api = MagicMock()
        with patch(
            "officials.service.moodle.team_writeback.MoodleApi", return_value=api
        ):
            with self.assertNumQueries(1):
                results = sync_team_rename(self.team)
        assert {row["official_id"] for row in results} == {
            self.linked.pk,
            self.unlinked.pk,
        }
        linked = next(row for row in results if row["official_id"] == self.linked.pk)
        unlinked = next(
            row for row in results if row["official_id"] == self.unlinked.pk
        )
        assert linked["external_id"] is True
        assert linked["status"] == SYNCED
        assert unlinked["external_id"] is False
        api.update_user_team.assert_called_once_with(
            "9001", self.team.description, self.team.pk
        )

    @override_settings(MOODLE_TEAM_WRITEBACK_ENABLED=False)
    # query-assertion-exempt: hook outcome
    def test_hook_never_calls_moodle_when_disabled(self):
        with patch("officials.service.moodle.team_writeback.MoodleApi") as api_cls:
            with self.assertNumQueries(1):
                results = sync_team_rename(self.team)
        api_cls.assert_not_called()
        assert {row["status"] for row in results} == {DISABLED}

    @override_settings(
        MOODLE_TEAM_WRITEBACK_ENABLED=True,
        MOODLE_WSTOKEN="SECRET",
        MOODLE_URL="https://offd.de",
    )
    # query-assertion-exempt: hook outcome
    def test_hook_failure_is_safe_and_local_state_stays(self):
        api = MagicMock()
        api.update_user_team.side_effect = MoodleApiException(
            "invalidtoken https://offd.de/?wstoken=SECRET"
        )
        with patch(
            "officials.service.moodle.team_writeback.MoodleApi", return_value=api
        ):
            with self.assertNumQueries(1):
                results = sync_team_rename(self.team)
        linked = next(row for row in results if row["official_id"] == self.linked.pk)
        assert linked["status"] == FAILED
        assert "invalidtoken" in linked["error"]
        assert "SECRET" not in linked["error"]
        assert "offd.de" not in linked["error"]
        self.linked.refresh_from_db()
        assert self.linked.team_id == self.team.pk
