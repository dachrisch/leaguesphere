import threading
from datetime import date

import pytest
import requests
from django.test import override_settings

from officials.models import MoodleCourseSignup
from officials.service.moodle.course_signup_sync import sync_course_signups
from officials.tests.fake_moodle import build_server


@pytest.fixture
def fake_moodle():
    server = build_server(port=0, slow_seconds=2)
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
