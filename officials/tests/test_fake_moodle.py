import threading
from datetime import date

import pytest
import requests
from django.test import override_settings

from officials.models import MoodleCourseSignup
from officials.service.moodle.course_signup_sync import sync_course_signups
from officials.service.moodle.moodle_api import MoodleApi
from officials.tests.fake_moodle import (
    ONE_DAY_COURSE,
    PARTICIPANT_IDS,
    build_server,
)


@pytest.fixture
def fake_moodle_server():
    server = build_server(port=0, slow_seconds=5)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    with override_settings(MOODLE_URL=url, MOODLE_WSTOKEN="any-token"):
        yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def fake_moodle(fake_moodle_server):
    yield f"http://127.0.0.1:{fake_moodle_server.server_address[1]}"


@pytest.mark.django_db
def test_sync_against_the_fake(fake_moodle, django_assert_num_queries):
    with django_assert_num_queries(9):
        result = sync_course_signups(date.today().year, time_budget=1)

    assert [(f.course_id, f.reason) for f in result.failed_courses] == [
        (902, "nopermissions"),
        (903, "Zeitlimit"),
    ]
    assert result.courses_synced == 2
    stored = MoodleCourseSignup.objects.filter(course_id=901)
    assert sorted(stored.values_list("external_id", flat=True)) == ["424201", "424202"]


@pytest.mark.django_db
def test_one_day_course_without_end_date_is_found_by_its_name(
    fake_moodle, django_assert_num_queries
):
    target_year = date.today().year + 1
    with django_assert_num_queries(9):
        result = sync_course_signups(target_year, time_budget=1)

    assert result.failed_courses == []
    assert result.courses_synced == 2
    stored = MoodleCourseSignup.objects.filter(course_id=ONE_DAY_COURSE)
    assert sorted(stored.values_list("external_id", flat=True)) == sorted(
        str(user_id) for user_id in PARTICIPANT_IDS
    )
    assert set(stored.values_list("course_end_date", flat=True)) == {
        date(target_year, 2, 6)
    }


@pytest.mark.parametrize(
    "token,function,errorcode",
    [
        ("fake-bad-token", "core_course_get_courses_by_field", "invalidtoken"),
        ("any-token", "core_course_create_categories", "accessexception"),
    ],
)
def test_bad_token_and_unknown_functions_are_refused(
    fake_moodle, token, function, errorcode
):
    response = requests.get(
        f"{fake_moodle}/webservice/rest/server.php",
        {"wstoken": token, "wsfunction": function},
        timeout=5,
    )
    assert response.json()["errorcode"] == errorcode


def test_update_user_team_writes_the_fake_and_records_encoded_values(
    fake_moodle_server,
):
    url = f"http://127.0.0.1:{fake_moodle_server.server_address[1]}"
    with override_settings(MOODLE_URL=url, MOODLE_WSTOKEN="any-token"):
        MoodleApi().update_user_team("424201", "Süd & Co Herren", 901)

    assert fake_moodle_server.updates == [
        {
            "wstoken": "any-token",
            "moodlewsrestformat": "json",
            "wsfunction": "core_user_update_users",
            "users[0][id]": "424201",
            "users[0][customfields][0][type]": "teamname",
            "users[0][customfields][0][value]": "Süd & Co Herren",
            "users[0][customfields][1][type]": "teamid",
            "users[0][customfields][1][value]": "901",
        }
    ]
