"""A stand-in for offd.de, for tests and for clicking through locally.

    python -m officials.tests.fake_moodle --port 8099

then set ``MOODLE_URL=http://127.0.0.1:8099`` and any ``MOODLE_WSTOKEN`` in
``.env``. All data is invented. It only answers reading functions, and it shows
our assumptions about Moodle, not how offd.de really behaves
(``manage.py moodle_probe`` checks that).

Token ``fake-bad-token`` is refused, course 902 fails, course 903 answers slowly.
"""

import argparse
import json
import time
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")
FAILING_COURSE = 902
SLOW_COURSE = 903
ONE_DAY_COURSE = 1101
FUNCTIONS = [
    "core_course_get_courses_by_field",
    "core_enrol_get_enrolled_users",
    "core_webservice_get_site_info",
]
PARTICIPANT_IDS = [424201, 424202]
TEACHER_ID = 424299


def _timestamp(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, tzinfo=BERLIN).timestamp())


def _course(course_id, name, category, day, start=None, shortname=None):
    start_day = start or day
    return {
        "id": course_id,
        "fullname": name,
        "shortname": shortname or name,
        "categoryid": category,
        "startdate": _timestamp(start_day) if start_day else 0,
        "enddate": _timestamp(day) if day else 0,
        "visible": 1,
    }


def courses():
    year = date.today().year
    one_day = date(year + 1, 2, 6)
    return [
        _course(801, "F3 Lehrgang (Vorjahr)", 2, date(year - 1, 2, 7)),
        _course(901, "F2 Lehrgang Nord", 3, date(year, 12, 31)),
        _course(FAILING_COURSE, "F3 Lehrgang (Fehler)", 2, date(year, 12, 31)),
        _course(SLOW_COURSE, "F4 Lehrgang (langsam)", 8, date(year, 12, 31)),
        _course(1001, "F2 Lehrgang Süd", 3, date(year + 1, 1, 17)),
        # Like offd.de: no enddate for one-day courses, the day is in the name.
        _course(
            ONE_DAY_COURSE,
            f"F4 Seminar English {one_day:%d.%m.%Y}",
            8,
            None,
            start=date(year, 11, 13),
            shortname=f"F4 {one_day:%d.%m.%y}",
        ),
        _course(15, "Dauerkurs", 1, None),
    ]


def participants():
    students = [
        {"id": user_id, "fullname": "Geheim", "roles": [{"roleid": 5}]}
        for user_id in PARTICIPANT_IDS
    ]
    teacher = {"id": TEACHER_ID, "fullname": "Geheim", "roles": [{"roleid": 3}]}
    return students + [teacher]


def error(code):
    return {"exception": "moodle_exception", "errorcode": code, "message": code}


def answer(params, slow_seconds):
    if params.get("wstoken") == "fake-bad-token":
        return error("invalidtoken")
    function = params.get("wsfunction")
    if function == "core_webservice_get_site_info":
        return {"release": "4.5 (fake)", "functions": [{"name": n} for n in FUNCTIONS]}
    if function == "core_course_get_courses_by_field":
        return {"courses": courses()}
    if function == "core_enrol_get_enrolled_users":
        course_id = int(params.get("courseid", 0))
        if course_id == FAILING_COURSE:
            return error("nopermissions")
        if course_id == SLOW_COURSE:
            time.sleep(slow_seconds)
        return participants()
    if function == "core_user_update_users":
        return []
    return error("accessexception")


def build_server(port: int, slow_seconds: float = 15) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            params = dict(parse_qsl(urlsplit(self.path).query))
            self._record(params)
            self._reply(params)

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            body = dict(parse_qsl(self.rfile.read(length).decode()))
            params = {**dict(parse_qsl(urlsplit(self.path).query)), **body}
            self._record(params)
            self._reply(params)

        def _record(self, params):
            if params.get("wsfunction") == "core_user_update_users":
                self.server.updates.append(params)

        def _reply(self, params):
            payload = json.dumps(answer(params, slow_seconds)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            """Silent: the request line holds the token."""

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.updates = []
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8099)
    server = build_server(parser.parse_args().port)
    print(f"Fake Moodle on http://127.0.0.1:{server.server_address[1]}")
    server.serve_forever()


if __name__ == "__main__":
    main()
