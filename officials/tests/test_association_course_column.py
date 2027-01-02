from datetime import date, timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from gamedays.models import Association
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.service.course_signups import last_course_sync
from officials.models import MoodleCourseSignup, Official, OfficialLicense
from officials.service.moodle.moodle_service import MoodleService
from officials.tests.setup_factories.db_setup_officials import DbSetupOfficials
from officials.tests.setup_factories.factories_officials import (
    OfficialFactory,
    OfficialLicenseHistoryFactory,
)
from officials.urls import OFFICIALS_ASSOCIATION_LIST

HEADER = "Lizenzlehrgang</th>"


def sign_up(external_id, course_id, name, day, level="F2"):
    MoodleCourseSignup.objects.create(
        external_id=external_id,
        course_id=course_id,
        course_name=name,
        license_level=level,
        course_start_date=day,
        course_end_date=day,
        synced_at=timezone.now(),
    )


class AssociationListFixture(TestCase):
    def setUp(self):
        cache.clear()
        self.team = DbSetupOfficials().create_officials_and_team()
        self.team.association = Association.objects.get(abbr="ABBR")
        self.team.save()
        self.association = self.team.association
        self.url = reverse(
            "association-officials", kwargs={"slug": self.association.slug}
        )
        self.today = date.today()
        patcher = patch.object(
            MoodleService, "get_user_emails_by_external_ids", return_value={}
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def login(self, username="staff", is_staff=True):
        self.client.force_login(
            DBSetup().create_new_user(username=username, is_staff=is_staff)
        )

    def get(self):
        pin_request_path_caches()
        response = self.client.get(self.url)
        assert response.status_code == 200
        return response.content.decode()

    def add_officials(self, number):
        licence = OfficialLicense.objects.get(pk=1)
        for i in range(number):
            official = OfficialFactory(
                first_name=f"Extra{i}",
                last_name=f"Official{i}",
                team=self.team,
                external_id=f"extra-{i}",
            )
            OfficialLicenseHistoryFactory(license=licence, official=official)
            sign_up(f"extra-{i}", 1, "F2 Nord", self.today)


class AssociationCourseColumnTest(AssociationListFixture):
    def test_staff_sees_level_course_and_day(self):
        sign_up("5", 1, "F2 Nord", date(self.today.year + 1, 1, 17))
        self.login()
        with self.assertNumQueries(11):
            content = self.get()
        assert HEADER in content
        assert f"F2 – F2 Nord – 17.01.{self.today.year + 1}" in content
        assert "Stand: " in content

    def test_association_account_sees_it(self):
        sign_up("5", 1, "F2 Nord", self.today)
        self.login("ABBR", is_staff=False)
        with self.assertNumQueries(11):
            content = self.get()
        assert HEADER in content and "F2 Nord" in content

    def test_anonymous_sees_neither_column_nor_course(self):
        sign_up("5", 1, "F2 Nord", self.today)
        with self.assertNumQueries(6):
            content = self.get()
        self.assert_no_course_data(content)

    def test_other_account_sees_neither_column_nor_course(self):
        sign_up("5", 1, "F2 Nord", self.today)
        self.login("OTHER", is_staff=False)
        with self.assertNumQueries(9):
            content = self.get()
        self.assert_no_course_data(content)

    def assert_no_course_data(self, content):
        assert HEADER not in content
        assert "F2 Nord" not in content
        assert "Stand: " not in content

    def test_past_courses_are_hidden_and_todays_is_shown(self):
        sign_up("5", 1, "Vorbei", self.today - timedelta(days=1))
        sign_up("5", 2, "Heute", self.today)
        sign_up("5", 3, "Ohne Tag", None)
        self.login()
        with self.assertNumQueries(11):
            content = self.get()
        assert "Heute" in content
        assert "Vorbei" not in content and "Ohne Tag" not in content

    def test_never_synced_is_said(self):
        self.login()
        with self.assertNumQueries(11):
            content = self.get()
        assert "Noch nie synchronisiert" in content

    def test_query_count_does_not_grow_with_officials(self):
        sign_up("5", 1, "F2 Nord", self.today)
        self.login()
        few = self._queries()
        self.add_officials(8)
        with self.assertNumQueries(few):
            content = self.get()
        assert content.count("F2 Nord") == 9
        assert Official.objects.count() == 10

    def _queries(self) -> int:
        """What this page costs right now, after one-time caches are warm."""
        self.get()
        with CaptureQueriesContext(connection) as captured:
            self.get()
        return len(captured)


class LastCourseSyncTest(AssociationListFixture):
    def test_stand_ignores_courses_that_are_over(self):
        old = timezone.now() - timedelta(days=30)
        sign_up("5", 1, "Vorbei", self.today - timedelta(days=400))
        MoodleCourseSignup.objects.update(synced_at=timezone.now())
        sign_up("5", 2, "Kommt", self.today)
        MoodleCourseSignup.objects.filter(course_id=2).update(synced_at=old)
        with self.assertNumQueries(1):
            assert last_course_sync(self.today) == old

    def test_stand_is_empty_without_upcoming_courses(self):
        sign_up("5", 1, "Vorbei", self.today - timedelta(days=1))
        with self.assertNumQueries(1):
            assert last_course_sync(self.today) is None
