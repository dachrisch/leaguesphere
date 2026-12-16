import time
from datetime import date
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.db import OperationalError
from django.test import TestCase, override_settings
from django.utils import timezone

from officials.models import MoodleCourseSignup, Official, OfficialLicenseHistory
from officials.service.moodle.course_signup_sync import sync_course_signups
from officials.service.moodle.moodle_api import (
    READ_ONLY_FUNCTIONS,
    ApiUpdateUser,
    LicenseCourse,
    MoodleApi,
    MoodleApiException,
)
from officials.tests.setup_factories.db_setup_officials import DbSetupOfficials


def course(course_id):
    return LicenseCourse(
        course_id=course_id,
        name=f"Kurs {course_id}",
        license_level="F2",
        start_date=date(2027, 1, 17),
        end_date=date(2027, 1, 17),
    )


def raw_course():
    return {
        "id": 1,
        "fullname": "F2 Lehrgang 17.01.2027",
        "shortname": "F2",
        "categoryid": 3,
        "startdate": 0,
        "enddate": 0,
    }


class FakeApi:
    """Course id -> student ids, or an exception to raise, or seconds to sleep."""

    def __init__(self, students, courses=None):
        self.students = students
        self.courses = courses

    def list_license_courses(self, year, today):
        if isinstance(self.courses, Exception):
            raise self.courses
        courses = self.students if self.courses is None else self.courses
        return [course(course_id) for course_id in courses]

    def get_course_student_ids(self, course_id):
        answer = self.students[course_id]
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, float):
            time.sleep(answer)
            return []
        return answer


def stored():
    return sorted(MoodleCourseSignup.objects.values_list("course_id", "external_id"))


def store(course_id, external_id):
    MoodleCourseSignup.objects.create(
        external_id=external_id,
        course_id=course_id,
        course_name="alt",
        license_level="F2",
        synced_at=timezone.now(),
    )


class SyncCourseSignupsTest(TestCase):
    def sync(self, api, **kwargs):
        return sync_course_signups(2027, api=api, today=date(2026, 12, 14), **kwargs)

    def test_stores_signups_and_counts_unmatched(self):
        DbSetupOfficials().create_officials_and_team()
        official = Official.objects.exclude(external_id=None).first()

        # per course: savepoint, delete, insert, release - then one for officials
        with self.assertNumQueries(9):
            result = self.sync(FakeApi({1: [official.external_id, "999"], 2: ["999"]}))

        assert (result.courses_synced, result.signups_stored) == (2, 3)
        assert result.unmatched_signups == 2
        assert result.failed_courses == []
        signup = MoodleCourseSignup.objects.get(course_id=1, external_id="999")
        assert signup.course_name == "Kurs 1"
        assert signup.license_level == "F2"
        assert signup.course_end_date == date(2027, 1, 17)

    def test_resync_removes_unenrolled_and_adds_no_duplicates(self):
        self.sync(FakeApi({1: ["11", "12"]}))
        with self.assertNumQueries(5):
            self.sync(FakeApi({1: ["12"]}))
        assert stored() == [(1, "12")]

    def test_course_not_returned_keeps_rows(self):
        store(5, "11")
        with self.assertNumQueries(5):
            self.sync(FakeApi({1: ["12"]}))
        assert stored() == [(1, "12"), (5, "11")]

    def test_failed_course_keeps_rows_others_continue(self):
        store(1, "11")
        store(3, "13")
        api = FakeApi(
            {
                1: MoodleApiException("keine Rollen geliefert"),
                2: ["12"],
                3: KeyError("id"),
            }
        )
        with self.assertNumQueries(5):
            result = self.sync(api)

        assert stored() == [(1, "11"), (2, "12"), (3, "13")]
        assert result.courses_synced == 1
        assert [(f.course_id, f.name, f.reason) for f in result.failed_courses] == [
            (1, "Kurs 1", "keine Rollen geliefert"),
            (3, "Kurs 3", "KeyError"),
        ]

    def test_course_list_failure_changes_nothing(self):
        store(1, "11")
        with self.assertNumQueries(0):
            with self.assertRaises(MoodleApiException):
                self.sync(FakeApi({}, courses=MoodleApiException("invalidtoken")))
        assert stored() == [(1, "11")]

    def test_slow_course_is_reported_as_timeout(self):
        store(2, "11")
        with self.assertNumQueries(5):
            result = self.sync(FakeApi({1: ["12"], 2: 1.0}), time_budget=0.2)
        assert [(f.course_id, f.reason) for f in result.failed_courses] == [
            (2, "Zeitlimit")
        ]
        assert stored() == [(1, "12"), (2, "11")]

    def test_never_updates_users_or_officials(self):
        """The real read-only client runs the sync; only reads reach Moodle."""
        DbSetupOfficials().create_officials_and_team()
        officials = list(Official.objects.values().order_by("pk"))
        histories = OfficialLicenseHistory.objects.count()
        asked = []

        def moodle(url, data=None, timeout=None):
            asked.append(parse_qs(urlparse(url).query)["wsfunction"])
            if "get_courses_by_field" in url:
                payload = {"courses": [raw_course()]}
            else:
                payload = [{"id": 999, "roles": [{"roleid": 5}]}]
            return type("Answer", (), {"json": lambda self: payload})()

        with override_settings(MOODLE_URL="http://moodle.test", MOODLE_WSTOKEN="x"):
            with patch("requests.get", moodle), patch("requests.post", moodle):
                with patch.object(MoodleApi, "update_user") as update_user:
                    with self.assertNumQueries(5):
                        result = sync_course_signups(2027, today=date(2026, 12, 14))
        assert result.signups_stored == 1
        assert asked and all(f[0] in READ_ONLY_FUNCTIONS for f in asked)
        update_user.assert_not_called()
        assert list(Official.objects.values().order_by("pk")) == officials
        assert OfficialLicenseHistory.objects.count() == histories

    def test_a_write_attempt_on_the_sync_client_is_refused(self):
        with patch("requests.get") as get, patch("requests.post") as post:
            with self.assertNumQueries(0), self.assertRaises(MoodleApiException):
                MoodleApi(read_only=True).update_user(ApiUpdateUser("11", 1, 1))
        get.assert_not_called()
        post.assert_not_called()

    def test_a_year_without_license_courses_is_an_error_and_changes_nothing(self):
        store(1, "11")
        with (
            self.assertNumQueries(0),
            self.assertRaisesRegex(MoodleApiException, "2027"),
        ):
            self.sync(FakeApi({}, courses=[]))
        assert stored() == [(1, "11")]

    def test_course_without_students_is_emptied(self):
        store(1, "11")
        with self.assertNumQueries(3):  # savepoint, delete, release
            result = self.sync(FakeApi({1: []}))
        assert (result.courses_synced, result.signups_stored) == (1, 0)
        assert stored() == []

    def test_without_an_api_it_uses_the_read_only_client(self):
        with patch(
            "officials.service.moodle.course_signup_sync.MoodleApi"
        ) as moodle_api:
            api = moodle_api.return_value
            api.list_license_courses.return_value = []

            with self.assertNumQueries(0), self.assertRaises(MoodleApiException):
                sync_course_signups(2027, today=date(2026, 12, 14))

        moodle_api.assert_called_once_with(read_only=True)

    def test_database_conflict_fails_that_course_only(self):
        """Two syncs at once can deadlock on MariaDB."""
        store(1, "11")
        real_bulk_create = MoodleCourseSignup.objects.bulk_create

        def deadlock_on_first_course(rows):
            rows = list(rows)
            if rows[0].course_id == 1:
                raise OperationalError(1213, "Deadlock found")
            return real_bulk_create(rows)

        with patch.object(
            MoodleCourseSignup.objects, "bulk_create", deadlock_on_first_course
        ):
            # course 1: savepoint, delete, rollback, release; course 2 as usual
            with self.assertNumQueries(9):
                result = self.sync(FakeApi({1: ["12"], 2: ["12"]}))

        assert [(f.course_id, f.reason) for f in result.failed_courses] == [
            (1, "Datenbankfehler")
        ]
        assert (result.courses_synced, result.signups_stored) == (1, 1)
        assert stored() == [(1, "11"), (2, "12")]
