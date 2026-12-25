from datetime import date
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.menu import OfficialsMenu
from officials.service.moodle.course_signup_sync import FailedCourse, SyncResult
from officials.service.moodle.moodle_api import MoodleApiException
from officials.urls import OFFICIALS_COURSE_SIGNUP_SYNC

SYNC = "officials.course_signup_views.sync_course_signups"


class CourseSignupSyncViewTest(TestCase):
    def setUp(self):
        self.url = reverse(OFFICIALS_COURSE_SIGNUP_SYNC)
        self.year = date.today().year
        pin_request_path_caches()

    def login(self, username="staff", is_staff=True):
        self.client.force_login(
            User.objects.create_user(username=username, is_staff=is_staff)
        )

    def test_anonymous_is_sent_to_the_login(self):
        with patch(SYNC) as sync, self.assertNumQueries(1):
            response = self.client.post(self.url, {"year": self.year})
        assert response.status_code == 302
        assert "login" in response.url
        sync.assert_not_called()

    def test_non_staff_accounts_are_refused(self):
        for username in ("someone", "offd", "afvby"):
            self.login(username, is_staff=False)
            with patch(SYNC) as sync:
                with self.assertNumQueries(4):
                    response = self.client.post(self.url, {"year": self.year})
            assert response.status_code == 403, username
            sync.assert_not_called()

    def test_get_offers_the_years_and_syncs_nothing(self):
        self.login()
        with patch(SYNC) as sync:
            with self.assertNumQueries(4):
                response = self.client.get(self.url)
        assert response.context["years"] == [
            self.year - 2,
            self.year - 1,
            self.year,
            self.year + 1,
        ]
        assert response.context["selected_year"] == self.year
        sync.assert_not_called()

    def test_post_syncs_the_chosen_year_and_shows_the_result(self):
        self.login()
        result = SyncResult(4, 31, 6, [FailedCourse(9, "F3 Kurs Nord", "Zeitlimit")])
        with patch(SYNC, return_value=result) as sync:
            with self.assertNumQueries(4):
                response = self.client.post(self.url, {"year": self.year + 1})
        sync.assert_called_once_with(self.year + 1)
        content = response.content.decode()
        assert "Kurse synchronisiert: <strong>4</strong>" in content
        assert "Anmeldungen gespeichert: <strong>31</strong>" in content
        assert "ohne Offiziellen: <strong>6</strong>" in content
        assert "F3 Kurs Nord" in content and "Zeitlimit" in content

    def test_year_outside_the_choice_is_rejected(self):
        self.login()
        for value in ("1999", "abc", ""):
            with patch(SYNC) as sync:
                with self.assertNumQueries(4):
                    response = self.client.post(self.url, {"year": value})
            assert response.status_code == 400, value
            sync.assert_not_called()

    def test_moodle_failure_shows_the_error_code(self):
        self.login()
        with patch(SYNC, side_effect=MoodleApiException("invalidtoken")):
            with self.assertNumQueries(4):
                response = self.client.post(self.url, {"year": self.year})
        assert response.status_code == 200
        assert "invalidtoken" in response.content.decode()

    @override_settings(MOODLE_URL="https://moodle.example")
    def test_menu_entry_follows_the_moodle_report_condition(self):
        request = self.client.get("/").wsgi_request
        for is_superuser, expected in ((True, True), (False, False)):
            request.user = User(username="x", is_superuser=is_superuser)
            with self.assertNumQueries(0):
                names = [
                    item.get("name") for item in OfficialsMenu().get_menu_items(request)
                ]
            assert ("Moodle Kurse synchronisieren" in names) is expected
