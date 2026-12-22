import os
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
from django.conf import settings
from django.test import override_settings

from officials.service.moodle.moodle_api import (
    MoodleApi,
    MoodleApiException,
    ApiUpdateUser,
    MoodleAuth,
    ApiUserInfo,
    ApiCourses,
    ApiParticipants,
    ApiExams,
    ApiExam,
    ApiExamResult,
)


class TestMoodleApi:

    @pytest.mark.skipif(
        "CIRCLECI" in os.environ
        or settings.MOODLE_URL is None
        or settings.MOODLE_URL == "None",
        reason="Moodle URL not configured",
    )
    def test_get_all_courses(self):
        moodle_api = MoodleApi()
        all_courses: ApiCourses = moodle_api.get_courses()
        assert len(all_courses.get_all()) > 1

    @pytest.mark.skipif(
        "CIRCLECI" in os.environ
        or settings.MOODLE_URL is None
        or settings.MOODLE_URL == "None",
        reason="Moodle URL not configured",
    )
    def test_get_all_participants_for_course(self):
        moodle_api = MoodleApi()
        participants: ApiParticipants = moodle_api.get_participants_for_course(5)
        all_participants: list[ApiUserInfo] = participants.get_all()
        assert len(all_participants) == 4
        assert (
            str(all_participants[3])
            == "11: Testuser, Y -> Ich finde mein Team nicht. (-99)"
        )

    @pytest.mark.skipif(
        "CIRCLECI" in os.environ
        or settings.MOODLE_URL is None
        or settings.MOODLE_URL == "None",
        reason="Moodle URL not configured",
    )
    def test_get_all_exams_for_course(self):
        moodle_api = MoodleApi()
        api_exams: ApiExams = moodle_api.get_exams_for_course(5)
        all_exams: list[ApiExam] = api_exams.get_all()
        assert len(all_exams) == 1
        assert str(all_exams[0]) == "5: quiz_id=1 -> grade: 10.0"

    @pytest.mark.skipif(
        "CIRCLECI" in os.environ
        or settings.MOODLE_URL is None
        or settings.MOODLE_URL == "None",
        reason="Moodle URL not configured",
    )
    def test_get_user_result_for_exam(self):
        moodle_api = MoodleApi()
        result: ApiExamResult = moodle_api.get_user_result_for_exam(11, 1)
        assert result.get_result() == 1

    @pytest.mark.skipif(
        "CIRCLECI" in os.environ
        or settings.MOODLE_URL is None
        or settings.MOODLE_URL == "None",
        reason="Moodle URL not configured",
    )
    def test_get_user_result_for_non_existing_exam(self):
        moodle_api = MoodleApi()
        result: ApiExamResult = moodle_api.get_user_result_for_exam(7, 1)
        assert result.get_result() is None

    @pytest.mark.skipif(
        "CIRCLECI" in os.environ
        or settings.MOODLE_URL is None
        or settings.MOODLE_URL == "None",
        reason="Moodle URL not configured",
    )
    def test_get_user_info(self):
        moodle_api = MoodleApi()
        user_info: ApiUserInfo = moodle_api.get_user_info_by_id(11)
        assert user_info.get_first_name() == "Y"
        assert user_info.get_last_name() == "Testuser"
        assert user_info.get_team() == "Ich finde mein Team nicht."
        assert user_info.get_team_id() == "-99"


class TestMoodleApiBatchUserInfos:
    @staticmethod
    def _moodle_response(user_ids):
        return [
            {"id": int(user_id), "email": f"user{user_id}@example.com"}
            for user_id in user_ids
        ]

    @patch("officials.service.moodle.moodle_api.requests")
    def test_users_are_requested_in_batches(self, requests_mock):
        requests_mock.post.side_effect = [
            _FakeResponse(self._moodle_response(range(100))),
            _FakeResponse(self._moodle_response(range(100, 150))),
        ]

        user_infos = MoodleApi().get_user_infos_by_ids(range(150))

        assert requests_mock.post.call_count == 2
        assert requests_mock.get.call_count == 0
        assert len(user_infos) == 150
        first_batch_data = requests_mock.post.call_args_list[0].kwargs["data"]
        assert ("values[0]", "0") in first_batch_data
        assert ("values[99]", "99") in first_batch_data
        assert user_infos["42"].get_email() == "user42@example.com"

    @patch("officials.service.moodle.moodle_api.requests")
    def test_requests_time_out(self, requests_mock):
        requests_mock.post.return_value = _FakeResponse([])

        MoodleApi().get_user_infos_by_ids([1])

        assert (
            requests_mock.post.call_args.kwargs["timeout"] == MoodleApi.REQUEST_TIMEOUT
        )

    @patch("officials.service.moodle.moodle_api.requests")
    def test_duplicate_ids_are_requested_once(self, requests_mock):
        requests_mock.post.return_value = _FakeResponse(self._moodle_response([7]))

        user_infos = MoodleApi().get_user_infos_by_ids([7, 7, "7", None])

        assert requests_mock.post.call_count == 1
        assert requests_mock.post.call_args.kwargs["data"] == [("values[0]", "7")]
        assert list(user_infos) == ["7"]

    @patch("officials.service.moodle.moodle_api.requests")
    def test_moodle_error_payload_yields_no_user_infos(self, requests_mock):
        requests_mock.post.return_value = _FakeResponse(
            {
                "exception": "moodle_exception",
                "errorcode": "invalidtoken",
                "message": "Invalid token - token not found",
            }
        )

        assert MoodleApi().get_user_infos_by_ids([1, 2, 3]) == {}


class TestMoodleOutage:
    """A Moodle that does not answer must not break the pages that list e-mails."""

    @pytest.mark.parametrize(
        "failure",
        [requests.ConnectionError("down"), requests.Timeout("slow"), ValueError("x")],
    )
    def test_user_lookup_degrades_to_no_user_infos(self, failure):
        with patch("requests.post", side_effect=failure):
            assert MoodleApi().get_user_infos_by_ids([1, 2]) == {}


class TestMoodleUrlShape:
    """The instance answers at the root of ``settings.MOODLE_URL``.

    Until 2026-11-13 Moodle was served under ``/offd/moodle``, so every URL was
    built as ``f"{MOODLE_URL}/moodle/..."``. After the cutover the droplet
    answers at the root and that prefix 404s — which is not a loud failure:
    ``requests`` receives an HTML error page, ``.json()`` raises, and the licence
    report dies with an error that says nothing about the URL. These assertions
    are the cheap guard against a prefix creeping back in.
    """

    def test_webservice_url_uses_the_configured_root(self):
        with override_settings(MOODLE_URL="https://offd.de", MOODLE_WSTOKEN="tok"):
            url = MoodleApi().moodle_url

        assert url.startswith(
            "https://offd.de/webservice/rest/server.php?wstoken=tok"
            "&moodlewsrestformat=json"
        )
        assert "/moodle/" not in url

    def test_token_url_uses_the_configured_root(self):
        with override_settings(MOODLE_URL="https://offd.de", MOODLE_WSTOKEN="tok"):
            with patch("officials.service.moodle.moodle_api.requests.get") as get:
                get.return_value.json.return_value = {"token": "x"}
                MoodleApi().confirm_user_auth("user", "pass")

        assert get.call_args.args[0] == "https://offd.de/login/token.php"


class TestMoodleApiReadOnly:
    """The sync and the probe talk to a real Moodle with a writable token.

    Read-only mode must therefore refuse every function outside the four reads
    before any request leaves the process.
    """

    READ_FUNCTIONS = [
        "core_webservice_get_site_info",
        "core_course_get_courses_by_field",
        "core_enrol_get_enrolled_users",
        "core_user_get_users_by_field",
    ]

    @pytest.mark.parametrize("function", READ_FUNCTIONS)
    @patch("officials.service.moodle.moodle_api.requests")
    def test_allows_the_four_read_functions(self, requests_mock, function):
        requests_mock.get.return_value = _FakeResponse({})

        MoodleApi(read_only=True)._send_request(f"&wsfunction={function}")

        requests_mock.get.assert_called_once()

    @patch("officials.service.moodle.moodle_api.requests")
    def test_rejects_update_user(self, requests_mock):
        with pytest.raises(MoodleApiException):
            MoodleApi(read_only=True).update_user(ApiUpdateUser("11", 1, 1))

        requests_mock.get.assert_not_called()
        requests_mock.post.assert_not_called()

    @pytest.mark.parametrize(
        "params",
        [
            "&wsfunction=core_user_update_users&users[0][id]=1",
            "&wsfunction=mod_quiz_get_quizzes_by_courses&courseids[0]=1",
            "&field=id&values[0]=1",
        ],
    )
    @patch("officials.service.moodle.moodle_api.requests")
    def test_rejects_other_and_missing_functions(self, requests_mock, params):
        with pytest.raises(MoodleApiException):
            MoodleApi(read_only=True)._send_request(params)

        requests_mock.get.assert_not_called()
        requests_mock.post.assert_not_called()

    @pytest.mark.parametrize(
        "params",
        [
            "&wsfunction=core_course_get_courses_by_field&wsfunction=core_user_update_users",
            "&wsfunction=core_user_update_users&wsfunction=core_course_get_courses_by_field",
            "&wsfunction=core_course_get_courses_by_field&wsfunction=core_course_get_courses_by_field",
        ],
    )
    @patch("officials.service.moodle.moodle_api.requests")
    def test_rejects_a_duplicated_wsfunction(self, requests_mock, params):
        with pytest.raises(MoodleApiException):
            MoodleApi(read_only=True)._send_request(params)

        requests_mock.get.assert_not_called()

    @pytest.mark.parametrize(
        "data",
        [
            {"wsfunction": "core_user_update_users"},
            [("wsfunction", "core_user_update_users")],
            "wsfunction=core_user_update_users",
            b"wsfunction=core_user_update_users",
            {b"wsfunction": "core_user_update_users"},
            [(b"wsfunction", "core_user_update_users")],
            {"wsfunction[0]": "core_user_update_users"},
        ],
    )
    @patch("officials.service.moodle.moodle_api.requests")
    def test_rejects_wsfunction_in_the_post_data(self, requests_mock, data):
        with pytest.raises(MoodleApiException):
            MoodleApi(read_only=True)._send_request(
                "&wsfunction=core_user_get_users_by_field", data=data
            )

        requests_mock.post.assert_not_called()

    @patch("officials.service.moodle.moodle_api.requests")
    def test_allows_benign_post_data(self, requests_mock):
        requests_mock.post.return_value = _FakeResponse([])

        MoodleApi(read_only=True)._send_request(
            "&wsfunction=core_user_get_users_by_field", data=[("values[0]", "1")]
        )

        requests_mock.post.assert_called_once()

    @patch("officials.service.moodle.moodle_api.requests")
    def test_rejects_confirm_user_auth(self, requests_mock):
        with pytest.raises(MoodleApiException):
            MoodleApi(read_only=True).confirm_user_auth("user", "password")

        requests_mock.get.assert_not_called()

    def test_rejection_does_not_repeat_url_or_token(self):
        with override_settings(MOODLE_URL="https://offd.de", MOODLE_WSTOKEN="SECRET"):
            with pytest.raises(MoodleApiException) as raised:
                MoodleApi(read_only=True)._send_request(
                    "&wsfunction=core_user_update_users"
                )

        assert "SECRET" not in str(raised.value)
        assert "offd.de" not in str(raised.value)

    @patch("officials.service.moodle.moodle_api.requests")
    def test_default_client_stays_write_capable(self, requests_mock):
        requests_mock.get.return_value = _FakeResponse({})

        MoodleApi().update_user(ApiUpdateUser("11", 1, 1))

        requests_mock.get.assert_called_once()

    @patch("officials.service.moodle.moodle_api.requests")
    def test_update_user_team_encodes_teamname_and_teamid(self, requests_mock):
        requests_mock.get.return_value = _FakeResponse([])

        MoodleApi().update_user_team("11", "Süd & Co Herren", 7)

        url = requests_mock.get.call_args.args[0]
        params = parse_qs(urlsplit(url).query)
        assert params["wsfunction"] == ["core_user_update_users"]
        assert params["users[0][id]"] == ["11"]
        assert params["users[0][customfields][0][type]"] == ["teamname"]
        assert params["users[0][customfields][0][value]"] == ["Süd & Co Herren"]
        assert params["users[0][customfields][1][type]"] == ["teamid"]
        assert params["users[0][customfields][1][value]"] == ["7"]
        assert "%C3%BC" in url
        assert "S%C3%BCd+%26+Co" in url

    @patch("officials.service.moodle.moodle_api.requests")
    def test_update_user_still_writes_license_fields(self, requests_mock):
        requests_mock.get.return_value = _FakeResponse({})

        MoodleApi().update_user(ApiUpdateUser("11", 1, 1))

        url = requests_mock.get.call_args.args[0]
        params = parse_qs(urlsplit(url).query)
        assert params["users[0][customfields][0][type]"] == ["Lizenznummer"]
        assert params["users[0][customfields][0][value]"] == ["1"]
        assert params["users[0][customfields][1][type]"] == ["Lizenzstufe"]
        assert params["users[0][customfields][1][value]"] == ["F1"]

    @patch("officials.service.moodle.moodle_api.requests")
    def test_update_user_ignores_an_error_payload_as_before(self, requests_mock):
        payload = {"exception": "moodle_exception", "errorcode": "invalidtoken"}
        requests_mock.get.return_value = _FakeResponse(payload)

        MoodleApi().update_user(ApiUpdateUser("11", 1, 1))

        requests_mock.get.assert_called_once()

    @patch("officials.service.moodle.moodle_api.requests")
    def test_read_only_refuses_update_user_team_before_a_request(self, requests_mock):
        with pytest.raises(MoodleApiException):
            MoodleApi(read_only=True).update_user_team("11", "Team", 7)
        requests_mock.get.assert_not_called()

    @patch("officials.service.moodle.moodle_api.requests")
    def test_update_errors_raise_without_repeating_url_or_token(self, requests_mock):
        requests_mock.get.return_value = _FakeResponse(
            {"exception": "moodle_exception", "errorcode": "invalidtoken"}
        )
        with override_settings(MOODLE_URL="https://offd.de", MOODLE_WSTOKEN="SECRET"):
            with pytest.raises(MoodleApiException) as raised:
                MoodleApi().update_user_team("11", "Team", 7)
        assert str(raised.value) == "invalidtoken"
        assert "SECRET" not in str(raised.value)
        assert "offd.de" not in str(raised.value)

    @patch("officials.service.moodle.moodle_api.requests")
    def test_update_network_failure_raises_type_only(self, requests_mock):
        requests_mock.get.side_effect = requests.ConnectionError(
            "https://offd.de/?wstoken=SECRET down"
        )
        with override_settings(MOODLE_URL="https://offd.de", MOODLE_WSTOKEN="SECRET"):
            with pytest.raises(MoodleApiException) as raised:
                MoodleApi().update_user_team("11", "Team", 7)
        assert str(raised.value) == "ConnectionError"
        assert "SECRET" not in str(raised.value)


class _FakeResponse:
    def __init__(self, json_data):
        self._json_data = json_data

    def json(self):
        return self._json_data


class TestMoodleAuth:
    def test_an_error_payload_raises(self):
        with pytest.raises(MoodleApiException) as raised:
            MoodleAuth({"error": "invalidtoken"})

        assert "Moodle-Fehler: invalidtoken" == str(raised.value)

    def test_a_valid_payload_keeps_the_error_empty(self):
        auth = MoodleAuth({"token": "abc"})

        assert auth.error is None
