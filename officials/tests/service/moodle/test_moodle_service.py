import time
from unittest.mock import patch, MagicMock

import pytest
from django.core.cache import cache
from django.test import TestCase, override_settings

from officials.models import Official, OfficialLicenseHistory
from officials.service.boff_license_calculation import (
    LicenseCalculator,
    LicenseStrategy,
)
from officials.service.moodle.moodle_api import (
    MoodleApi,
    ApiCourse,
    ApiCourses,
    ApiParticipants,
    ApiUserInfo,
    ApiUpdateUser,
    ApiExams,
    ApiExamResult,
)
from officials.service.moodle.moodle_service import (
    MOODLE_EMAIL_CACHE_TTL,
    MoodleService,
    moodle_email_cache_key,
)
from officials.tests.setup_factories.db_setup_officials import DbSetupOfficials
from officials.tests.setup_factories.factories_officials import (
    OfficialLicenseHistoryFactory,
    OfficialLicenseFactory,
)


class TestLicenseCalculator:
    @pytest.mark.parametrize(
        "course_type, score, expected_license",
        [
            (LicenseStrategy.F1_LICENSE, 80, LicenseStrategy.F1_LICENSE),
            (LicenseStrategy.F1_LICENSE, 70, LicenseStrategy.F1_LICENSE),
            (LicenseStrategy.F1_LICENSE, 69, LicenseStrategy.F2_LICENSE),
            (LicenseStrategy.F1_LICENSE, 49, LicenseStrategy.F3_LICENSE),
            (LicenseStrategy.F1_LICENSE, 0, LicenseStrategy.NO_LICENSE),
            (LicenseStrategy.F2_LICENSE, 80, LicenseStrategy.F2_LICENSE),
            (LicenseStrategy.F2_LICENSE, 70, LicenseStrategy.F2_LICENSE),
            (LicenseStrategy.F2_LICENSE, 69, LicenseStrategy.F3_LICENSE),
            (LicenseStrategy.F2_LICENSE, 49, LicenseStrategy.NO_LICENSE),
            (LicenseStrategy.F3_LICENSE, 80, LicenseStrategy.F3_LICENSE),
            (LicenseStrategy.F3_LICENSE, 70, LicenseStrategy.F3_LICENSE),
            (LicenseStrategy.F3_LICENSE, 69, LicenseStrategy.F4_LICENSE),
            (LicenseStrategy.F3_LICENSE, 49, LicenseStrategy.NO_LICENSE),
            (LicenseStrategy.F4_LICENSE, 80, LicenseStrategy.F4_LICENSE),
            (LicenseStrategy.F4_LICENSE, 70, LicenseStrategy.F4_LICENSE),
            (LicenseStrategy.F4_LICENSE, 69, LicenseStrategy.NO_LICENSE),
        ],
    )
    def test_calculate_license(self, course_type, score, expected_license):
        license_calculator = LicenseCalculator()
        assert license_calculator.calculate(course_type, score) == expected_license

    def test_get_license_name(self):
        assert LicenseCalculator.get_license_name(LicenseStrategy.F1_LICENSE) == "F1"
        assert LicenseCalculator.get_license_name(LicenseStrategy.F2_LICENSE) == "F2"
        assert LicenseCalculator.get_license_name(LicenseStrategy.F3_LICENSE) == "F3"
        assert LicenseCalculator.get_license_name(LicenseStrategy.F4_LICENSE) == "F4"
        assert LicenseCalculator.get_license_name(LicenseStrategy.NO_LICENSE) == "-"


class TestMoodleService(TestCase):
    @patch.object(MoodleApi, "update_user")
    @patch.object(MoodleApi, "get_participants_for_course")
    @patch.object(MoodleApi, "get_user_info_by_id")
    def test_update_licenses_with_no_matching_category_id(
        self,
        user_mock: MagicMock,
        participants_mock: MagicMock,
        update_user_mock: MagicMock,
    ):
        course = ApiCourse(
            {
                "id": 1,
                "categoryid": 5,
                "enddate": time.time(),
                "fullname": "course name 4",
            }
        )
        moodle_service = MoodleService()
        with self.assertNumQueries(0):
            result = moodle_service.get_participants_from_course(course)
        participants_mock.assert_not_called()
        user_mock.assert_not_called()
        update_user_mock.assert_not_called()
        team_name_set_index, missed_official_index, course_result_index = 0, 1, 2
        assert len(result[team_name_set_index]) == 0
        assert len(result[missed_official_index]) == 0
        course_result = result[course_result_index]
        assert "course name 4" in course_result["course"]
        assert course_result["officials_count"] == 0
        assert len(course_result["officials"]) == 0

    @patch.object(MoodleApi, "update_user")
    @patch.object(MoodleApi, "get_user_result_for_exam")
    @patch.object(MoodleApi, "get_exams_for_course")
    @patch.object(MoodleApi, "get_participants_for_course")
    def test_update_licenses_no_matching_teams(
        self,
        participants_mock: MagicMock,
        exams_mock: MagicMock,
        result_exams_mock: MagicMock,
        update_user_mock: MagicMock,
    ):
        user_id = 1
        user_id_2 = 2
        exam_id = 75
        course = ApiCourse(
            {
                "id": 1,
                "categoryid": 2,
                "enddate": time.time(),
                "fullname": "course name 1",
            }
        )
        participants_mock.return_value = ApiParticipants(
            [
                {
                    "id": user_id,
                    "firstname": "moodle insert last",
                    "lastname": "moodle insert last",
                    "customfields": [
                        {"shortname": "teamname", "value": "teamname moodle"},
                        {"shortname": "teamid", "value": -1},
                        {"shortname": "Landesverband", "value": "Ja."},
                        {
                            "shortname": "LandesverbandAuswahl",
                            "value": "Association name",
                        },
                    ],
                    "roles": [{"roleid": 5}],
                },
                {
                    "id": user_id_2,
                    "firstname": "moodle insert last",
                    "lastname": "moodle insert last",
                    "customfields": [
                        {"shortname": "teamname", "value": "moodle teamname"},
                        {"shortname": "teamid", "value": -1},
                        {"shortname": "Landesverband", "value": "Ja."},
                        {
                            "shortname": "LandesverbandAuswahl",
                            "value": "Association name",
                        },
                    ],
                    "roles": [{"roleid": 5}],
                },
            ]
        )
        exams_mock.return_value = ApiExams(
            {
                "quizzes": [
                    {
                        "course": 1,
                        "grade": 100,
                        "id": 75,
                        "name": "Test - Lizenzprüfung / exam",
                    }
                ],
                "warnings": [],
            }
        )
        result_exams_mock.side_effect = {
            (user_id, exam_id): ApiExamResult(
                {
                    "attempts": [
                        {
                            "sumgrades": 50.1,
                        }
                    ],
                }
            ),
            (user_id_2, exam_id): ApiExamResult(
                {
                    "attempts": [
                        {
                            "sumgrades": 70,
                        }
                    ],
                }
            ),
        }.get
        moodle_service = MoodleService()
        with self.assertNumQueries(4):
            result = moodle_service.get_participants_from_course(course)
        assert participants_mock.call_count == 1
        team_name_set_index, missed_official_index, course_result_index = 0, 1, 2
        assert result[team_name_set_index] == {"moodle teamname", "teamname moodle"}
        assert len(result[missed_official_index]) == 2
        course_result = result[course_result_index]
        assert "course name 1" in course_result["course"]
        assert course_result["officials_count"] == 0
        assert len(course_result["officials"]) == 0
        update_user_mock.assert_not_called()

    @patch.object(MoodleApi, "update_user")
    @patch.object(MoodleApi, "get_user_result_for_exam")
    @patch.object(MoodleApi, "get_exams_for_course")
    @patch.object(MoodleApi, "get_participants_for_course")
    @patch.object(MoodleApi, "get_user_info_by_id")
    def test_update_licenses_create_official(
        self,
        user_mock: MagicMock,
        participants_mock: MagicMock,
        exams_mock: MagicMock,
        result_exams_mock: MagicMock,
        update_user_mock: MagicMock,
    ):
        user_id = 82
        team = DbSetupOfficials().create_officials_and_team()
        course = ApiCourse(
            {
                "id": 1,
                "categoryid": 4,
                "enddate": time.time(),
                "fullname": "course name",
            }
        )
        participants_mock.return_value = ApiParticipants(
            [
                {
                    "id": user_id,
                    "firstname": "moodle insert last",
                    "lastname": "moodle insert last",
                    "customfields": [
                        {"shortname": "teamname", "value": team.description},
                        {"shortname": "teamid", "value": team.pk},
                        {"shortname": "Landesverband", "value": "Ja."},
                        {
                            "shortname": "LandesverbandAuswahl",
                            "value": "Association name",
                        },
                    ],
                    "roles": [{"roleid": 5}],
                },
            ]
        )
        exams_mock.return_value = ApiExams(
            {
                "quizzes": [
                    {
                        "course": 1,
                        "grade": 100,
                        "id": 75,
                        "name": "Test - Lizenzprüfung / exam",
                    }
                ],
                "warnings": [],
            }
        )
        result_exams_mock.return_value = ApiExamResult(
            {
                "attempts": [
                    {
                        "sumgrades": 69.1,
                    }
                ],
            }
        )
        user_mock.side_effect = {
            user_id: ApiUserInfo(
                [
                    {
                        "firstname": "moodle insert last",
                        "lastname": "moodle insert last",
                        "id": user_id,
                        "customfields": [
                            {"shortname": "teamname", "value": team.description},
                            {"shortname": "teamid", "value": team.pk},
                            {"shortname": "Landesverband", "value": "Ja."},
                            {
                                "shortname": "LandesverbandAuswahl",
                                "value": "Association name",
                            },
                        ],
                    }
                ]
            ),
        }.get
        moodle_service = MoodleService()
        with self.assertNumQueries(10):
            result = moodle_service.get_participants_from_course(course)
            created_official: Official = Official.objects.last()
            assert created_official.last_name == "moodle insert last"
            assert created_official.association.name == "Association name"
            assert (
                OfficialLicenseHistory.objects.get(official=created_official).result
                == 70
            )
        team_name_set_index, missed_official_index, course_result_index = 0, 1, 2
        course_result = result[course_result_index]
        assert "course name" in course_result["course"]
        assert course_result["officials_count"] == 1
        assert len(course_result["officials"]) == 1
        assert len(result[team_name_set_index]) == 0
        assert len(result[missed_official_index]) == 0
        actual_api_user_update: ApiUpdateUser = update_user_mock.call_args[0][0]
        assert actual_api_user_update.user_id == user_id
        assert actual_api_user_update.license_number == created_official.pk
        assert actual_api_user_update.license_name == "F1"

    @patch.object(MoodleApi, "update_user")
    @patch.object(MoodleApi, "get_user_result_for_exam")
    @patch.object(MoodleApi, "get_exams_for_course")
    @patch.object(MoodleApi, "get_participants_for_course")
    def test_update_licenses_update_official(
        self,
        participants_mock: MagicMock,
        exams_mock: MagicMock,
        result_exams_mock: MagicMock,
        update_user_mock: MagicMock,
    ):
        team = DbSetupOfficials().create_officials_and_team()
        # id workaround need to be done due testdatabase ids are not reset
        official: Official = Official.objects.last()
        official.external_id = 7
        official.save()
        course = ApiCourse(
            {
                "id": 1,
                "categoryid": 3,
                "enddate": time.time(),
                "fullname": "course name 2",
            }
        )
        participants_mock.return_value = ApiParticipants(
            [
                {
                    "id": official.external_id,
                    "firstname": "first_name moodle insert last",
                    "lastname": "last_name moodle insert last",
                    "customfields": [
                        {"shortname": "teamname", "value": team.description},
                        {"shortname": "teamid", "value": team.pk},
                        {"shortname": "Landesverband", "value": "Nein."},
                    ],
                    "roles": [{"roleid": 5}],
                },
            ]
        )
        exams_mock.return_value = ApiExams(
            {
                "quizzes": [
                    {
                        "course": 1,
                        "grade": 100,
                        "id": 75,
                        "name": "Test - Lizenzprüfung / exam",
                    }
                ],
                "warnings": [],
            }
        )
        result_exams_mock.return_value = ApiExamResult(
            {
                "attempts": [
                    {
                        "sumgrades": 69.9,
                    }
                ],
            }
        )
        moodle_service = MoodleService()
        with self.assertNumQueries(8):
            result = moodle_service.get_participants_from_course(course)
            updated_official: Official = Official.objects.get(pk=official.pk)
            assert updated_official.last_name == "last_name moodle insert last"
            assert updated_official.association is None
            assert (
                OfficialLicenseHistory.objects.filter(official=updated_official).count()
                == 2
            )
            assert (
                OfficialLicenseHistory.objects.filter(official=updated_official)
                .last()
                .result
                == 70
            )
        team_name_set_index, missed_official_index, course_result_index = 0, 1, 2
        course_result = result[course_result_index]
        assert "course name 2" in course_result["course"]
        assert course_result["officials_count"] == 1
        assert len(course_result["officials"]) == 1
        assert len(result[team_name_set_index]) == 0
        assert len(result[missed_official_index]) == 0
        actual_api_user_update: ApiUpdateUser = update_user_mock.call_args[0][0]
        assert actual_api_user_update.user_id == updated_official.external_id
        assert actual_api_user_update.license_number == updated_official.pk
        assert actual_api_user_update.license_name == "F2"

    @patch.object(MoodleApi, "update_user")
    @patch.object(MoodleApi, "get_user_result_for_exam")
    @patch.object(MoodleApi, "get_exams_for_course")
    @patch.object(MoodleApi, "get_participants_for_course")
    def test_update_licenses_and_dont_create_new_license_due_failing_exam_result(
        self,
        participants_mock: MagicMock,
        exams_mock: MagicMock,
        result_exams_mock: MagicMock,
        update_user_mock: MagicMock,
    ):
        team = DbSetupOfficials().create_officials_and_team()
        official: Official = Official.objects.last()
        OfficialLicenseHistoryFactory(
            official=official,
            license=OfficialLicenseFactory(id=2, name="F3"),
            result=60,
        )
        course = ApiCourse(
            {
                "id": 1,
                "categoryid": 3,
                "enddate": time.time(),
                "fullname": "course name 2",
            }
        )
        participants_mock.return_value = ApiParticipants(
            [
                {
                    "id": official.external_id,
                    "firstname": "first_name moodle insert last",
                    "lastname": "last_name moodle insert last",
                    "customfields": [
                        {"shortname": "teamname", "value": team.description},
                        {"shortname": "teamid", "value": team.pk},
                        {"shortname": "Landesverband", "value": "Nein."},
                    ],
                    "roles": [{"roleid": 5}],
                },
            ]
        )
        exams_mock.return_value = ApiExams(
            {
                "quizzes": [
                    {
                        "course": 1,
                        "grade": 100,
                        "id": 75,
                        "name": "Test - Lizenzprüfung / exam",
                    }
                ],
                "warnings": [],
            }
        )
        result_exams_mock.return_value = ApiExamResult(
            {
                "attempts": [
                    {
                        "sumgrades": 68.9,
                    }
                ],
            }
        )
        moodle_service = MoodleService()
        with self.assertNumQueries(8):
            result = moodle_service.get_participants_from_course(course)
            updated_official: Official = Official.objects.get(pk=official.pk)
            assert updated_official.last_name == "last_name moodle insert last"
            assert updated_official.association is None
            assert (
                OfficialLicenseHistory.objects.filter(
                    official=updated_official, license=LicenseStrategy.F3_LICENSE
                ).count()
                == 1
            )
            assert (
                OfficialLicenseHistory.objects.filter(official=updated_official)
                .last()
                .result
                == 69
            )
        team_name_set_index, missed_official_index, course_result_index = 0, 1, 2
        course_result = result[course_result_index]
        assert "course name 2" in course_result["course"]
        assert course_result["officials_count"] == 1
        assert len(course_result["officials"]) == 1
        assert len(result[team_name_set_index]) == 0
        assert len(result[missed_official_index]) == 0
        actual_api_user_update: ApiUpdateUser = update_user_mock.call_args[0][0]
        assert actual_api_user_update.user_id == updated_official.external_id
        assert actual_api_user_update.license_number == updated_official.pk
        assert actual_api_user_update.license_name == "F3"

    @patch.object(MoodleApi, "update_user")
    @patch.object(MoodleApi, "get_user_result_for_exam")
    @patch.object(MoodleApi, "get_exams_for_course")
    @patch.object(MoodleApi, "get_participants_for_course")
    def test_update_licenses_user_has_no_result(
        self,
        participants_mock: MagicMock,
        exams_mock: MagicMock,
        result_exams_mock: MagicMock,
        update_user_mock: MagicMock,
    ):
        team = DbSetupOfficials().create_officials_and_team()
        official: Official = Official.objects.last()
        official.external_id = 7
        official.save()
        course = ApiCourse(
            {
                "id": 1,
                "categoryid": 3,
                "enddate": time.time(),
                "fullname": "course name 3",
            }
        )
        participants_mock.return_value = ApiParticipants(
            [
                {
                    "id": official.external_id,
                    "firstname": "first_name moodle insert last",
                    "lastname": "last_name moodle insert last",
                    "customfields": [
                        {"shortname": "teamname", "value": team.description},
                        {"shortname": "teamid", "value": team.pk},
                        {"shortname": "Landesverband", "value": "Nein."},
                    ],
                    "roles": [{"roleid": 5}],
                },
            ]
        )
        exams_mock.return_value = ApiExams(
            {
                "quizzes": [
                    {
                        "course": 1,
                        "grade": 100,
                        "id": 75,
                        "name": "Test - Lizenzprüfung / exam",
                    }
                ],
                "warnings": [],
            }
        )
        result_exams_mock.return_value = ApiExamResult(
            {
                "attempts": [],
            }
        )
        moodle_service = MoodleService()
        with self.assertNumQueries(3):
            result = moodle_service.get_participants_from_course(course)
        update_user_mock.assert_not_called()
        team_name_set_index, missed_official_index, course_result_index = 0, 1, 2
        course_result = result[course_result_index]
        assert "course name 3" in course_result["course"]
        assert course_result["officials_count"] == 1
        assert "XXX" in course_result["officials"][0]
        assert len(course_result["officials"]) == 1
        assert len(result[team_name_set_index]) == 0
        assert len(result[missed_official_index]) == 0

    @patch("officials.service.moodle.moodle_service.connections.close_all")
    @patch.object(MoodleApi, "get_courses")
    def test_update_licenses_reports_an_empty_course_list(
        self, get_courses, close_all_mock
    ):
        get_courses.return_value = ApiCourses({"courses": []})
        with self.assertNumQueries(0):
            result, _duration = MoodleService().update_licenses()
        assert result["items_result_list"] == 0
        assert result["team_writeback_issues"] == []
        close_all_mock.assert_called_once()

    @patch("officials.service.moodle.moodle_service.connections.close_all")
    @patch.object(MoodleService, "get_participants_from_course")
    @patch.object(MoodleApi, "get_courses")
    def test_update_licenses_aggregates_course_results_and_writeback_issues(
        self, get_courses, participants_mock, close_all_mock
    ):
        get_courses.return_value = ApiCourses(
            {
                "courses": [
                    {
                        "id": 1,
                        "categoryid": 5,
                        "enddate": time.time(),
                        "fullname": "course",
                    }
                ]
            }
        )
        issue = {"official_id": 7, "status": "disabled", "error": ""}
        participants_mock.return_value = (
            set(),
            [],
            {"course": "x", "team_writeback_issues": [issue]},
        )
        with self.assertNumQueries(0):
            result, _duration = MoodleService().update_licenses()
        assert result["items_result_list"] == 1
        assert result["team_writeback_issues"] == [issue]

    @patch.object(MoodleApi, "get_participants_for_course")
    def test_get_all_users_for_course(self, participants_mock: MagicMock):
        course_id = 57
        participants_mock.return_value = ApiParticipants(
            [
                {
                    "id": 1,
                    "customfields": [
                        {
                            "name": "Teamname",
                            "shortname": "teamname",
                            "type": "text",
                            "value": "Team 1",
                        },
                        {
                            "name": "Lizenzstufe",
                            "shortname": "Lizenzstufe",
                            "type": "menu",
                            "value": "F1",
                        },
                        {
                            "name": "Möchtest du für deinen Landesverband pfeifen?",
                            "shortname": "Landesverband",
                            "type": "menu",
                            "value": "Nein.",
                        },
                        {
                            "name": "Zu welchem Landesverband gehörst du?",
                            "shortname": "LandesverbandAuswahl",
                            "type": "menu",
                            "value": "LV1",
                        },
                        {
                            "name": "Team-Id",
                            "shortname": "teamid",
                            "type": "text",
                            "value": "1",
                        },
                    ],
                    "roles": [{"roleid": 5}],
                },
                {
                    "id": 5,
                    "customfields": [
                        {
                            "name": "Teamname",
                            "shortname": "teamname",
                            "type": "text",
                            "value": "Team 2",
                        },
                        {
                            "name": "Lizenzstufe",
                            "shortname": "Lizenzstufe",
                            "type": "menu",
                            "value": "F1",
                        },
                        {
                            "name": "Möchtest du für deinen Landesverband pfeifen?",
                            "shortname": "Landesverband",
                            "type": "menu",
                            "value": "Ja.",
                        },
                        {
                            "name": "Zu welchem Landesverband gehörst du?",
                            "shortname": "LandesverbandAuswahl",
                            "type": "menu",
                            "value": "LV2",
                        },
                        {
                            "name": "Team-Id",
                            "shortname": "teamid",
                            "type": "text",
                            "value": "2",
                        },
                    ],
                    "roles": [{"roleid": 5}],
                },
                {
                    "id": 7,
                    "customfields": [
                        {
                            "name": "Teamname",
                            "shortname": "teamname",
                            "type": "text",
                            "value": "Langenfeld Longhorns",
                        },
                        {
                            "name": "Lizenznummer",
                            "shortname": "Lizenznummer",
                            "type": "text",
                            "value": "220",
                        },
                        {
                            "name": "Lizenzstufe",
                            "shortname": "Lizenzstufe",
                            "type": "menu",
                            "value": "F1",
                        },
                        {
                            "name": "Möchtest du für deinen Landesverband pfeifen?",
                            "shortname": "Landesverband",
                            "type": "menu",
                            "value": "Ja.",
                        },
                        {
                            "name": "Zu welchem Landesverband gehörst du?",
                            "shortname": "LandesverbandAuswahl",
                            "type": "menu",
                            "value": "Nordrhein-Westfalen",
                        },
                        {
                            "name": "Team-Id",
                            "shortname": "teamid",
                            "type": "text",
                            "value": "128",
                        },
                    ],
                    "roles": [{"roleid": 5}],
                },
            ]
        )
        moodle_service = MoodleService()
        with self.assertNumQueries(0):
            result = moodle_service.get_all_users_for_course(course_id)
        assert result == [1, 5, 7]

        participants_mock.assert_called_once_with(57)

    @patch.object(MoodleApi, "confirm_user_auth")
    @patch.object(MoodleApi, "get_user_info_by_username")
    @patch.object(Official.objects, "get")
    def test_moodle_login_with_username(
        self, official_mock: MagicMock, user_info_mock: MagicMock, auth_mock: MagicMock
    ):
        official_mock.return_value.pk = 7
        user_info_mock.return_value = ApiUserInfo(
            [
                {
                    "firstname": "firstname",
                    "lastname": "lastname",
                    "id": 7,
                    "customfields": [
                        {"shortname": "teamname", "value": "team.description"},
                        {"shortname": "teamid", "value": "team.pk"},
                        {"shortname": "Landesverband", "value": "Ja."},
                        {
                            "shortname": "LandesverbandAuswahl",
                            "value": "Association name",
                        },
                    ],
                }
            ]
        )
        moodle_service = MoodleService()
        with self.assertNumQueries(0):
            official_id = moodle_service.login("username", "secret-password")
        assert official_id == 7
        auth_mock.assert_called_with("username", "secret-password")
        user_info_mock.assert_called_with("username")
        pass

    @patch.object(MoodleApi, "confirm_user_auth")
    @patch.object(MoodleApi, "get_user_info_by_email")
    @patch.object(MoodleApi, "get_user_info_by_username")
    @patch.object(Official.objects, "get")
    def test_moodle_login_with_email(
        self,
        official_mock: MagicMock,
        user_username_mock: MagicMock,
        user_email_mock: MagicMock,
        _,
    ):
        official_mock.return_value.pk = 5
        user_username_mock.side_effect = IndexError("list index out of range")
        user_email_mock.return_value = ApiUserInfo(
            [
                {
                    "firstname": "firstname email",
                    "lastname": "lastname email",
                    "id": 5,
                    "customfields": [
                        {"shortname": "teamname", "value": "team.description email"},
                        {"shortname": "teamid", "value": "team.pk email"},
                        {"shortname": "Landesverband", "value": "Ja."},
                        {
                            "shortname": "LandesverbandAuswahl",
                            "value": "Association name email",
                        },
                    ],
                }
            ]
        )
        moodle_service = MoodleService()
        with self.assertNumQueries(0):
            official_id = moodle_service.login("username@email.org", "secret-password")
        assert official_id == 5
        user_email_mock.assert_called_with("username@email.org")


class TestMoodleLinkPaths:
    """Profile and course links must not carry the pre-cutover ``/moodle`` prefix.

    ``_get_ahref`` concatenates ``settings.MOODLE_URL`` with these paths, so a
    stale prefix produces a link that looks plausible and 404s for the teacher
    clicking it — nothing in the request path would surface that.
    """

    def test_link_paths_have_no_legacy_prefix(self):
        assert MoodleService.MOODLE_PROFILE == "/user/profile.php"
        assert MoodleService.MOODLE_COURSE == "/course/edit.php"

    def test_profile_link_renders_against_the_configured_root(self):
        service = MoodleService.__new__(MoodleService)

        with override_settings(MOODLE_URL="https://offd.de"):
            html = service._get_ahref_for_moodle_profile(4711)

        assert html == (
            '<a href="https://offd.de/user/profile.php?id=4711" '
            'target="_blank">4711</a>'
        )


class TestMoodleEmailCache(TestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    @staticmethod
    def _api_user_info(external_id, email):
        return ApiUserInfo({"id": int(external_id), "email": email})

    @patch.object(MoodleApi, "get_user_infos_by_ids")
    def test_emails_are_cached_between_calls(self, get_user_infos_by_ids: MagicMock):
        get_user_infos_by_ids.return_value = {"5": self._api_user_info(5, "a@x.de")}
        moodle_service = MoodleService()

        first = moodle_service.get_user_emails_by_external_ids(["5"])
        with self.assertNumQueries(0):
            second = moodle_service.get_user_emails_by_external_ids(["5"])

        assert first == {"5": "a@x.de"}
        assert second == {"5": "a@x.de"}
        get_user_infos_by_ids.assert_called_once_with(["5"])

    @patch.object(MoodleApi, "get_user_infos_by_ids")
    def test_only_uncached_ids_are_requested(self, get_user_infos_by_ids: MagicMock):
        cache.set(moodle_email_cache_key("5"), "a@x.de", MOODLE_EMAIL_CACHE_TTL)
        get_user_infos_by_ids.return_value = {"7": self._api_user_info(7, "b@x.de")}
        moodle_service = MoodleService()

        with self.assertNumQueries(0):
            result = moodle_service.get_user_emails_by_external_ids(["5", "7"])

        assert result == {"5": "a@x.de", "7": "b@x.de"}
        get_user_infos_by_ids.assert_called_once_with(["7"])

    @patch.object(MoodleApi, "get_user_infos_by_ids")
    def test_unknown_id_is_cached_as_empty_email(
        self, get_user_infos_by_ids: MagicMock
    ):
        get_user_infos_by_ids.return_value = {}
        moodle_service = MoodleService()

        first = moodle_service.get_user_emails_by_external_ids(["9"])
        with self.assertNumQueries(0):
            second = moodle_service.get_user_emails_by_external_ids(["9"])

        assert first == {"9": ""}
        assert second == {"9": ""}
        get_user_infos_by_ids.assert_called_once_with(["9"])

    @patch.object(MoodleApi, "get_user_infos_by_ids")
    def test_duplicate_ids_are_requested_once(self, get_user_infos_by_ids: MagicMock):
        get_user_infos_by_ids.return_value = {"5": self._api_user_info(5, "a@x.de")}
        moodle_service = MoodleService()

        with self.assertNumQueries(0):
            result = moodle_service.get_user_emails_by_external_ids(["5", "5", "5"])

        assert result == {"5": "a@x.de"}
        get_user_infos_by_ids.assert_called_once_with(["5"])

    @patch.object(MoodleApi, "get_user_infos_by_ids", return_value={})
    def test_empty_id_list_does_not_call_moodle(self, get_user_infos_by_ids: MagicMock):
        with self.assertNumQueries(0):
            assert MoodleService().get_user_emails_by_external_ids([]) == {}
        get_user_infos_by_ids.assert_not_called()

    @patch("officials.service.moodle.moodle_service.cache")
    @patch.object(MoodleApi, "get_user_infos_by_ids")
    def test_emails_are_stored_with_the_configured_ttl(
        self, get_user_infos_by_ids: MagicMock, cache_mock: MagicMock
    ):
        get_user_infos_by_ids.return_value = {"5": self._api_user_info(5, "a@x.de")}
        cache_mock.get_many.return_value = {}

        with self.assertNumQueries(0):
            MoodleService().get_user_emails_by_external_ids(["5"])

        cache_mock.set_many.assert_called_once_with(
            {moodle_email_cache_key("5"): "a@x.de"}, MOODLE_EMAIL_CACHE_TTL
        )
        assert MOODLE_EMAIL_CACHE_TTL == 15 * 60


class TestTeamAuthoritativeSync(TestCase):
    """LeagueSphere owns the team assignment; Moodle is corrected, never trusted back."""

    @classmethod
    def setUpTestData(cls):
        from gamedays.tests.setup_factories.factories import TeamFactory

        cls.team_a = TeamFactory(
            name="Authoritative A", description="Authoritative Team A"
        )
        cls.team_b = TeamFactory(
            name="Authoritative B", description="Authoritative Team B"
        )
        cls.official = Official.objects.create(
            first_name="Local",
            last_name="Referee",
            team=cls.team_a,
            external_id="8101",
        )
        cls.course = ApiCourse(
            {
                "id": 1,
                "categoryid": 4,
                "enddate": time.time(),
                "fullname": "course",
            }
        )

    @staticmethod
    def info(teamname, teamid, external_id=8101, first_name="New", last_name="Name"):
        return ApiUserInfo(
            [
                {
                    "id": external_id,
                    "firstname": first_name,
                    "lastname": last_name,
                    "customfields": [
                        {"shortname": "teamname", "value": teamname},
                        {"shortname": "teamid", "value": teamid},
                        {"shortname": "Landesverband", "value": "Nein."},
                    ],
                }
            ]
        )

    @override_settings(MOODLE_TEAM_WRITEBACK_ENABLED=True)
    @patch.object(MoodleApi, "update_user_team")
    def test_new_official_adopts_the_moodle_team_without_local_assignment(
        self, update_mock: MagicMock
    ):
        with self.assertNumQueries(3):
            official = MoodleService().create_new_or_update_existing_official(
                self.info(self.team_a.description, self.team_a.pk, external_id=8102)
            )
        assert official.pk != self.official.pk
        assert str(official.external_id) == "8102"
        assert official.team_id == self.team_a.pk
        update_mock.assert_not_called()

    @override_settings(MOODLE_TEAM_WRITEBACK_ENABLED=True)
    @patch.object(MoodleApi, "update_user_team")
    def test_new_official_with_mismatched_teamid_is_resynced(
        self, update_mock: MagicMock
    ):
        with self.assertNumQueries(3):
            official = MoodleService().create_new_or_update_existing_official(
                self.info(self.team_a.description, self.team_b.pk, external_id=8103)
            )
        assert official.team_id == self.team_a.pk
        update_mock.assert_called_once_with(
            "8103", self.team_a.description, self.team_a.pk
        )

    @override_settings(MOODLE_TEAM_WRITEBACK_ENABLED=True)
    @patch.object(MoodleApi, "update_user_team")
    def test_existing_assigned_official_keeps_local_team_and_is_resynced(
        self, update_mock: MagicMock
    ):
        with self.assertNumQueries(4):
            official = MoodleService().create_new_or_update_existing_official(
                self.info(self.team_b.description, self.team_b.pk)
            )
            official.refresh_from_db()
        assert official.pk == self.official.pk
        assert official.team_id == self.team_a.pk
        update_mock.assert_called_once_with(
            "8101", self.team_a.description, self.team_a.pk
        )

    @override_settings(MOODLE_TEAM_WRITEBACK_ENABLED=True)
    @patch.object(MoodleApi, "update_user_team")
    @patch.object(MoodleApi, "get_user_result_for_exam")
    def test_sync_path_with_unknown_moodle_team_keeps_local_and_resyncs(
        self, exam_mock: MagicMock, update_mock: MagicMock
    ):
        exam_mock.return_value = ApiExamResult({"attempts": []})
        with patch.object(
            MoodleService,
            "create_new_or_update_license_history",
            return_value=None,
        ):
            with self.assertNumQueries(3):
                missing, missed, rows = MoodleService().get_info_of_user_with_result(
                    self.course, self.info("Unknown Moodle Team", "-1")
                )
        assert missing is None
        assert missed == []
        assert len(rows) == 1
        self.official.refresh_from_db()
        assert self.official.team_id == self.team_a.pk
        update_mock.assert_called_once_with(
            "8101", self.team_a.description, self.team_a.pk
        )

    @patch.object(MoodleApi, "update_user_team")
    def test_writeback_off_still_never_overwrites_local_team(
        self, update_mock: MagicMock
    ):
        with self.assertNumQueries(4):
            official = MoodleService().create_new_or_update_existing_official(
                self.info(self.team_b.description, self.team_b.pk)
            )
            official.refresh_from_db()
        assert official.team_id == self.team_a.pk
        update_mock.assert_not_called()

    @override_settings(MOODLE_TEAM_WRITEBACK_ENABLED=True)
    @patch.object(MoodleApi, "update_user_team")
    def test_matching_moodle_fields_do_not_trigger_a_write(
        self, update_mock: MagicMock
    ):
        with self.assertNumQueries(4):
            official = MoodleService().create_new_or_update_existing_official(
                self.info(self.team_a.description, self.team_a.pk)
            )
            official.refresh_from_db()
        assert official.team_id == self.team_a.pk
        update_mock.assert_not_called()

    @override_settings(MOODLE_TEAM_WRITEBACK_ENABLED=True)
    @patch.object(MoodleApi, "update_user_team")
    @patch.object(MoodleApi, "get_user_result_for_exam")
    def test_missing_moodle_teamname_field_on_new_official_is_reported(
        self, exam_mock: MagicMock, update_mock: MagicMock
    ):
        exam_mock.return_value = ApiExamResult({"attempts": []})
        info = ApiUserInfo(
            [
                {
                    "id": 8199,
                    "firstname": "New",
                    "lastname": "Name",
                    "customfields": [
                        {"shortname": "Landesverband", "value": "Nein."},
                    ],
                }
            ]
        )
        with self.assertNumQueries(1):
            missing, missed, rows = MoodleService().get_info_of_user_with_result(
                self.course, info
            )
        assert missing is None
        assert len(missed) == 1
        assert rows == []
        update_mock.assert_not_called()

    @override_settings(MOODLE_TEAM_WRITEBACK_ENABLED=True)
    @patch.object(MoodleApi, "update_user_team")
    @patch.object(MoodleApi, "get_user_result_for_exam")
    def test_unknown_association_is_still_reported(
        self, exam_mock: MagicMock, update_mock: MagicMock
    ):
        exam_mock.return_value = ApiExamResult({"attempts": []})
        info = ApiUserInfo(
            [
                {
                    "id": 8198,
                    "firstname": "New",
                    "lastname": "Name",
                    "customfields": [
                        {"shortname": "teamname", "value": self.team_a.description},
                        {"shortname": "teamid", "value": self.team_a.pk},
                        {"shortname": "Landesverband", "value": "Ja."},
                        {"shortname": "LandesverbandAuswahl", "value": "No Such"},
                    ],
                }
            ]
        )
        with self.assertNumQueries(4):
            missing, missed, rows = MoodleService().get_info_of_user_with_result(
                self.course, info
            )
        assert missing == self.team_a.description
        assert len(missed) == 1
        assert rows == []
        update_mock.assert_not_called()

    @override_settings(MOODLE_TEAM_WRITEBACK_ENABLED=True)
    @patch.object(MoodleApi, "update_user_team")
    @patch.object(MoodleApi, "get_user_result_for_exam")
    def test_missing_moodle_teamname_field_on_assigned_official_is_resynced(
        self, exam_mock: MagicMock, update_mock: MagicMock
    ):
        exam_mock.return_value = ApiExamResult({"attempts": []})
        info = ApiUserInfo(
            [
                {
                    "id": 8101,
                    "firstname": "New",
                    "lastname": "Name",
                    "customfields": [
                        {"shortname": "teamid", "value": self.team_b.pk},
                        {"shortname": "Landesverband", "value": "Nein."},
                    ],
                }
            ]
        )
        with patch.object(
            MoodleService,
            "create_new_or_update_license_history",
            return_value=None,
        ):
            with self.assertNumQueries(3):
                missing, missed, rows = MoodleService().get_info_of_user_with_result(
                    self.course, info
                )
        assert missing is None and missed == [] and len(rows) == 1
        update_mock.assert_called_once_with(
            "8101", self.team_a.description, self.team_a.pk
        )

    @patch.object(MoodleApi, "update_user")
    @patch.object(MoodleApi, "get_user_result_for_exam")
    @patch.object(MoodleApi, "get_exams_for_course")
    @patch.object(MoodleApi, "get_participants_for_course")
    def test_report_surfaces_a_divergent_local_team_when_writeback_is_off(
        self,
        participants_mock: MagicMock,
        exams_mock: MagicMock,
        exam_mock: MagicMock,
        update_mock: MagicMock,
    ):
        exams_mock.return_value = ApiExams(
            {
                "quizzes": [
                    {
                        "course": 1,
                        "grade": 100,
                        "id": 75,
                        "name": "Test - Lizenzprüfung / exam",
                    }
                ],
                "warnings": [],
            }
        )
        exam_mock.return_value = ApiExamResult({"attempts": []})
        participants_mock.return_value = ApiParticipants(
            [
                {
                    "id": 8101,
                    "firstname": "New",
                    "lastname": "Name",
                    "customfields": [
                        {"shortname": "teamname", "value": self.team_b.description},
                        {"shortname": "teamid", "value": self.team_b.pk},
                        {"shortname": "Landesverband", "value": "Nein."},
                    ],
                    "roles": [{"roleid": 5}],
                }
            ]
        )
        with self.assertNumQueries(3):
            team_names, missed, course_result = (
                MoodleService().get_participants_from_course(self.course)
            )
        assert team_names == set()
        assert missed == []
        assert course_result["team_writeback_issues"] == [
            {
                "official_id": self.official.pk,
                "status": "disabled",
                "error": "",
            }
        ]
        self.official.refresh_from_db()
        assert self.official.team_id == self.team_a.pk
        update_mock.assert_not_called()
