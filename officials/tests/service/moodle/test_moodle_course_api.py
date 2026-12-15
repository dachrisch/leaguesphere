import time
import traceback
from datetime import date, datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
import requests
from django.test import override_settings

from officials.service.moodle.moodle_api import MoodleApi, MoodleApiException

BERLIN = ZoneInfo("Europe/Berlin")
TODAY = date(2026, 12, 14)


def ts(year, month, day):
    return int(datetime(year, month, day, tzinfo=BERLIN).timestamp())


def course(course_id, category, start=0, end=0, fullname=None, shortname=None):
    return {
        "id": course_id,
        "fullname": fullname or f"Kurs {course_id}",
        "shortname": shortname or f"K{course_id}",
        "categoryid": category,
        "startdate": start,
        "enddate": end,
    }


def student(user_id, role=5):
    return {"id": user_id, "roles": [{"roleid": role}]}


class Response:
    def __init__(self, payload):
        self.payload = payload

    def json(self):
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


@pytest.fixture(autouse=True)
def moodle_settings():
    with override_settings(MOODLE_URL="http://moodle.test", MOODLE_WSTOKEN="SECRET"):
        yield


def list_courses(courses, year=2027):
    with patch("requests.get", return_value=Response({"courses": courses})):
        return MoodleApi().list_license_courses(year, TODAY)


def student_ids(payload):
    with patch("requests.post", return_value=Response(payload)) as post:
        return MoodleApi().get_course_student_ids(7), post


def test_lists_only_license_categories_of_the_year():
    courses = list_courses(
        [
            course(1, 4, end=ts(2027, 1, 17)),
            course(2, 3, end=ts(2027, 2, 1)),
            course(3, 99, end=ts(2027, 2, 1)),
            course(4, 2, end=ts(2026, 2, 1)),
            course(5, 8),
        ]
    )
    assert [(c.course_id, c.license_level) for c in courses] == [(1, "F1"), (2, "F2")]
    assert courses[0].name == "Kurs 1"
    assert courses[0].course_day == date(2027, 1, 17)


def test_course_without_end_date_uses_start_date():
    courses = list_courses([course(1, 2, start=ts(2027, 3, 6))])
    assert courses[0].end_date is None
    assert courses[0].course_day == date(2027, 3, 6)


def test_one_day_course_without_end_date_uses_the_date_in_the_fullname():
    courses = list_courses(
        [
            course(
                1,
                8,
                start=ts(2026, 11, 13),
                end=0,
                fullname="F4 Lehrgang 24.01.2027",
                shortname="F4 24.01.27",
            ),
            course(
                2,
                3,
                start=ts(2026, 11, 13),
                end=0,
                fullname="F3 Lehrgang 23.01.2027",
            ),
        ],
        year=2027,
    )
    assert [(c.course_id, c.end_date) for c in courses] == [
        (1, date(2027, 1, 24)),
        (2, date(2027, 1, 23)),
    ]
    assert courses[0].start_date == date(2026, 11, 13)
    assert courses[0].course_day == date(2027, 1, 24)


def test_one_day_course_falls_back_to_the_shortname():
    courses = list_courses(
        [
            course(
                1,
                8,
                start=ts(2026, 8, 19),
                end=0,
                fullname="F4 Belgium",
                shortname="F4 26.09.26",
            )
        ],
        year=2026,
    )
    assert courses[0].end_date == date(2026, 9, 26)


def test_one_day_course_prefers_a_full_date_in_the_shortname():
    courses = list_courses(
        [
            course(
                1,
                8,
                start=ts(2026, 8, 19),
                end=0,
                fullname="F4 Belgium",
                shortname="F4 26.09.2026",
            )
        ],
        year=2026,
    )
    assert courses[0].end_date == date(2026, 9, 26)


def test_impossible_date_in_the_name_falls_back_to_the_start_date():
    courses = list_courses(
        [
            course(
                1,
                8,
                start=ts(2026, 11, 13),
                end=0,
                fullname="F4 Lehrgang 31.02.2027",
            )
        ],
        year=2026,
    )
    assert courses[0].end_date is None
    assert courses[0].course_day == date(2026, 11, 13)


def test_course_without_a_date_in_its_name_keeps_the_start_date():
    courses = list_courses(
        [
            course(
                1,
                8,
                start=ts(2026, 11, 13),
                end=0,
                fullname="F4 Lehrgang",
                shortname="F4",
            )
        ],
        year=2026,
    )
    assert courses[0].end_date is None
    assert courses[0].course_day == date(2026, 11, 13)


def test_real_end_date_wins_over_the_date_in_the_name():
    courses = list_courses(
        [
            course(
                1,
                8,
                start=ts(2026, 11, 13),
                end=ts(2027, 1, 31),
                fullname="F4 Lehrgang 24.01.2027",
            )
        ],
        year=2027,
    )
    assert courses[0].end_date == date(2027, 1, 31)


def test_course_15_included_for_current_year_only():
    courses = [course(15, 99)]
    assert [c.license_level for c in list_courses(courses, year=2026)] == ["F1"]
    assert list_courses(courses, year=2027) == []


@pytest.fixture
def process_in_utc(monkeypatch):
    """Django sets the process to Europe/Berlin, which hides a naive conversion."""
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_midnight_berlin_keeps_the_day(process_in_utc):
    courses = list_courses([course(1, 4, end=ts(2027, 1, 17))])
    assert courses[0].end_date == date(2027, 1, 17)


@pytest.mark.parametrize(
    "call",
    [
        lambda api: api.list_license_courses(2027, TODAY),
        lambda api: api.get_course_student_ids(7),
    ],
)
def test_error_object_raises_with_errorcode(call):
    error = Response({"exception": "x", "errorcode": "invalidtoken"})
    with (
        patch("requests.get", return_value=error),
        patch("requests.post", return_value=error),
    ):
        with pytest.raises(MoodleApiException, match="^invalidtoken$"):
            call(MoodleApi())


def test_returns_distinct_student_ids_only():
    ids, post = student_ids([student(11), student(11), student(12, role=3)])
    assert ids == ["11"]
    assert post.call_args.kwargs["data"] == {
        "courseid": 7,
        "options[0][name]": "userfields",
        "options[0][value]": "id,roles",
    }


def test_empty_course_has_no_students():
    ids, _ = student_ids([])
    assert ids == []


@pytest.mark.parametrize(
    "payload",
    [
        [{"id": 11}],
        [{"id": 11, "roles": []}],
        # roles for the teacher only: the students would be dropped silently
        [{"id": 10, "roles": [{"roleid": 3}]}, {"id": 11}],
    ],
)
def test_participants_without_roles_raise(payload):
    with pytest.raises(MoodleApiException, match="keine Rollen geliefert"):
        student_ids(payload)


@pytest.mark.parametrize(
    "failure",
    [
        requests.ConnectionError("http://moodle.test/?wstoken=SECRET"),
        ValueError("no JSON from ?wstoken=SECRET"),
    ],
)
def test_network_error_does_not_leak_token(failure):
    def fail(*args, **kwargs):
        if isinstance(failure, ValueError):
            return Response(failure)
        raise failure

    with patch("requests.get", side_effect=fail):
        with pytest.raises(MoodleApiException) as raised:
            MoodleApi().list_license_courses(2027, TODAY)
    rendered = "".join(traceback.format_exception(raised.value))
    assert str(raised.value) == type(failure).__name__
    assert "SECRET" not in rendered


def test_a_participant_without_a_role_still_counts_as_listed():
    ids, _ = student_ids([student(11), {"id": 12, "roles": []}])
    assert ids == ["11"]


@pytest.mark.parametrize("payload", [{"error": "x"}, {"errorcode": "x"}])
def test_only_the_documented_error_shape_is_an_error(payload):
    with patch("requests.get", return_value=Response(payload)):
        if "errorcode" in payload:
            with pytest.raises(MoodleApiException):
                MoodleApi().read("&wsfunction=core_course_get_courses_by_field")
        else:
            assert MoodleApi().read("&wsfunction=core_course_get_courses_by_field")


@pytest.mark.parametrize("raw", [{"id": 5}, {"fullname": "x"}, "text"])
def test_a_malformed_course_is_a_moodle_error(raw):
    with pytest.raises(MoodleApiException, match="unerwartete Antwort"):
        list_courses([raw])
