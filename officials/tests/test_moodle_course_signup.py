from datetime import date

from django.contrib import admin
from django.db import IntegrityError, transaction
from django.test import RequestFactory, TestCase
from django.utils import timezone

from officials.models import MoodleCourseSignup


def make_signup(**overrides):
    values = {
        "external_id": "11",
        "course_id": 5,
        "course_name": "F2 Lehrgang",
        "license_level": "F2",
        "course_start_date": date(2027, 1, 16),
        "course_end_date": date(2027, 1, 17),
        "synced_at": timezone.now(),
    }
    values.update(overrides)
    return MoodleCourseSignup(**values)


class MoodleCourseSignupTest(TestCase):
    def test_course_day_prefers_end_date(self):
        with self.assertNumQueries(0):
            assert make_signup().course_day == date(2027, 1, 17)

    def test_course_day_falls_back_to_start_date(self):
        with self.assertNumQueries(0):
            assert make_signup(course_end_date=None).course_day == date(2027, 1, 16)
            assert (
                make_signup(course_end_date=None, course_start_date=None).course_day
                is None
            )

    def test_one_row_per_course_and_user(self):
        make_signup().save()
        with self.assertNumQueries(4):  # savepoint, insert, rollback, release
            with self.assertRaises(IntegrityError), transaction.atomic():
                make_signup().save()

    def test_admin_is_read_only(self):
        model_admin = admin.site._registry[MoodleCourseSignup]
        request = RequestFactory().get("/admin/")
        with self.assertNumQueries(0):
            assert not model_admin.has_add_permission(request)
            assert not model_admin.has_change_permission(request)
