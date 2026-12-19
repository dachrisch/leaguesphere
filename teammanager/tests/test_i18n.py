"""teammanager CSV import: messages in both languages, and the view's branches.

The view is called directly (no middleware) so ``translation.override`` is the
language in charge, and its template render is stubbed out: these tests are
about the message and the redirect the view produces, not the page around it.
"""

from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser, User
from django.contrib.messages.storage.base import BaseStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import HttpResponse
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import translation

from gamedays.models import Team, UserProfile
from teammanager.views import uploadplayerscsv


class _RecordingStorage(BaseStorage):
    """Collect messages in memory; no session or cookie backend needed."""

    def __init__(self, request):
        super().__init__(request)
        self.recorded = []

    def add(self, level, message, extra_tags=""):
        self.recorded.append(str(message))

    def _get(self, *args, **kwargs):
        return [], True

    def _store(self, messages, response, *args, **kwargs):
        return []


class CsvUploadViewTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("csv-admin", password="pw")
        self.manager = User.objects.create_user("csv-manager", password="pw")
        self.team = Team.objects.create(
            name="CSV Team", description="CSV Team", location="Nuremberg"
        )

    def request(self, user, method="post", filename=None, content=b""):
        if method == "get":
            request = RequestFactory().get("/")
        else:
            files = {"file": SimpleUploadedFile(filename, content)} if filename else {}
            request = RequestFactory().post("/", files)
        request.user = user
        request._messages = _RecordingStorage(request)
        return request

    def call(self, request, team_id=None):
        with patch(
            "teammanager.views.render", return_value=HttpResponse()
        ) as render_mock:
            response = uploadplayerscsv(request, team_id=team_id or self.team.pk)
        return response, render_mock

    def test_anonymous_and_non_superuser_are_redirected_to_the_login(self):
        with self.assertNumQueries(0):
            anonymous, _ = self.call(self.request(AnonymousUser()))
            manager, _ = self.call(self.request(self.manager))
        assert anonymous.status_code == 302
        assert anonymous.url == reverse("login")
        assert manager.status_code == 302
        assert manager.url == reverse("login")

    def test_get_renders_the_upload_form(self):
        request = self.request(self.admin, method="get")

        with self.assertNumQueries(0):
            _response, render_mock = self.call(request)

        render_mock.assert_called_once_with(request, "uploadplayerscsv.html")

    def test_not_a_csv_file_message(self):
        request = self.request(self.admin, filename="p.txt")
        with translation.override("de"):
            with self.assertNumQueries(1):
                self.call(request)
        assert request._messages.recorded == ["THIS IS NOT A CSV FILE"]

        request = self.request(self.admin, filename="p.txt")
        with translation.override("en"):
            with self.assertNumQueries(1):
                self.call(request)
        assert request._messages.recorded == ["This is not a CSV file."]

    def test_team_not_found_message(self):
        request = self.request(self.admin, filename="p.csv")
        with translation.override("de"):
            with self.assertNumQueries(1):
                self.call(request, team_id=999999)
        assert request._messages.recorded == ["TEAM not Found"]

        request = self.request(self.admin, filename="p.csv")
        with translation.override("en"):
            with self.assertNumQueries(1):
                self.call(request, team_id=999999)
        assert request._messages.recorded == ["Team not found."]

    def test_a_csv_file_imports_the_rows(self):
        content = (
            "Firstname;Lastname;Playernumber;Position;Birthdate\n"
            "Max;Mustermann;7;Trainer;01.02.1990\n"
        )
        request = self.request(self.admin, filename="players.csv")

        # Pre-existing bug outside this lane: the view decodes with "ANSI",
        # which is not a Python codec, so no real upload reaches the import
        # loop. The decoded text is supplied directly to still exercise it.
        class _DecodedCsv:
            def decode(self, encoding):
                assert encoding == "ANSI"
                return content

        class _CsvUpload:
            name = "players.csv"

            def read(self):
                return _DecodedCsv()

        request.FILES["file"] = _CsvUpload()

        with self.assertNumQueries(8):
            response, _render = self.call(request)

        assert response.status_code == 302
        assert response.url == reverse("teamdetail", kwargs={"team_id": self.team.pk})
        assert UserProfile.objects.filter(
            team=self.team, firstname="Max", lastname="Mustermann"
        ).exists()
