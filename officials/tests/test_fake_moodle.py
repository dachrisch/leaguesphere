import threading
from datetime import date

import pytest
import requests
from django.test import override_settings

from officials.models import MoodleCourseSignup
from officials.service.moodle.course_signup_sync import sync_course_signups
from officials.tests.fake_moodle import (
    ONE_DAY_COURSE,
    PARTICIPANT_IDS,
    build_server,
)


@pytest.fixture
def fake_moodle():
    server = build_server(port=0, slow_seconds=5)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    with override_settings(MOODLE_URL=url, MOODLE_WSTOKEN="any-token"):
        yield url
    server.shutdown()
    server.server_close()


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
        ("any-token", "core_user_update_users", "accessexception"),
    ],
)
def test_bad_token_and_writes_are_refused(fake_moodle, token, function, errorcode):
    response = requests.get(
        f"{fake_moodle}/webservice/rest/server.php",
        {"wstoken": token, "wsfunction": function},
        timeout=5,
    )
    assert response.json()["errorcode"] == errorcode
