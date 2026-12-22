import json
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import List
from urllib.parse import parse_qs, urlencode
from zoneinfo import ZoneInfo

import requests
from requests import RequestException as RequestsRequestException
from django.conf import settings
from django.utils.translation import gettext, gettext as _

from officials.service.boff_license_calculation import (
    LicenseCalculator,
    LicenseStrategy,
)

logger = logging.getLogger(__name__)

MOODLE_TIME_ZONE = ZoneInfo("Europe/Berlin")
# Moodle course category -> license id
CATEGORY_LICENSE_MAP = {
    4: LicenseStrategy.F1_LICENSE,
    3: LicenseStrategy.F2_LICENSE,
    2: LicenseStrategy.F3_LICENSE,
    8: LicenseStrategy.F4_LICENSE,
}
# Counts as an F1 course whatever its category says
ALWAYS_RELEVANT_COURSE_ID = 15
# The only webservice functions the read-only client may call: the course sync
# and the probe need nothing else, and every write must be refused before it is
# sent - the Moodle token itself is not read-only.
READ_ONLY_FUNCTIONS = frozenset(
    {
        "core_webservice_get_site_info",
        "core_course_get_courses_by_field",
        "core_enrol_get_enrolled_users",
        "core_user_get_users_by_field",
    }
)


class FieldNotFoundException(Exception):
    def __init__(self, user_id, field, current_field):
        super().__init__(
            f"User-Id: {user_id} -> Field '{field}' not found. Instead got {json.dumps(current_field)}"
        )


class ApiUserInfo:
    def __init__(self, user_info_json):
        if isinstance(user_info_json, list):
            user_info_json = user_info_json[0]
        self.first_name = user_info_json.get("firstname", "")
        self.last_name = user_info_json.get("lastname", "")
        self.custom_fields = user_info_json.get("customfields", [{}, {}, {}])
        self.id = user_info_json.get("id", -1)
        self.email = user_info_json.get("email", "")

    def get_first_name(self) -> str:
        return self.first_name

    def get_last_name(self) -> str:
        return self.last_name

    def get_id(self) -> int:
        return self.id

    def get_email(self) -> str:
        return self.email

    def get_team(self) -> str:
        return self._get_custom_field_value("teamname")

    def get_team_id(self) -> str:
        return self._get_custom_field_value("teamid")

    def get_association(self) -> str:
        return self._get_custom_field_value("LandesverbandAuswahl")

    def whistle_for_association(self) -> bool:
        value = self._get_custom_field_value("Landesverband")
        return value == "Ja."

    def _get_custom_field_value(self, expected_field_name):
        found_entry = {}
        try:
            for item in self.custom_fields:
                if item.get("shortname") == expected_field_name:
                    found_entry = item
                    break
        except IndexError:
            return ""
        if found_entry == {}:
            raise FieldNotFoundException(
                self.id, expected_field_name, self.custom_fields
            )
        return found_entry.get("value", "")

    def __str__(self):
        return f"{self.id}: {self.last_name}, {self.first_name} -> {self.get_team()} ({self.get_team_id()})"


class ApiCourse:
    def __init__(self, course_json, ignore_year: bool = False):
        self.ignore_year = ignore_year
        self.end_date = datetime.fromtimestamp(course_json["enddate"])
        self.license_id = self._map_category_to_license_id(course_json["categoryid"])
        self.course_id = course_json["id"]
        self.name = course_json["fullname"]

    def __str__(self):
        return f"{self.course_id}: license_id {self.license_id} # {self.end_date}"

    def __repr__(self):
        return f'ApiCourse(course_json={{"id": {self.course_id}, "enddate":{self.end_date}}})'

    # noinspection PyMethodMayBeStatic
    def _map_category_to_license_id(self, category_id):
        return CATEGORY_LICENSE_MAP.get(category_id)

    def is_relevant(self):
        year = datetime.today().year
        if self.course_id == 15:
            return True
        return (self.end_date.year == year or self.ignore_year) and self.license_id in [
            LicenseStrategy.F1_LICENSE,
            LicenseStrategy.F2_LICENSE,
            LicenseStrategy.F3_LICENSE,
            LicenseStrategy.F4_LICENSE,
        ]

    def get_id(self):
        return self.course_id

    def get_year(self):
        return self.end_date.year

    def get_date(self):
        return self.end_date

    def get_license_id(self):
        if self.course_id == 15:
            return 1
        return self.license_id

    def get_name(self):
        return self.name


class ApiCourses:
    def __init__(self, courses_json, ignore_year: bool = False):
        all_courses = courses_json.get("courses", [])
        self.courses = []
        for current_course in all_courses:
            self.courses += [ApiCourse(current_course, ignore_year)]

    def __str__(self):
        return f"Number courses: {len(self.courses)}"

    def get_all(self) -> List[ApiCourse]:
        return self.courses


class ApiExam:
    def __init__(self, quiz_json):
        self.id = quiz_json["id"]
        self.course_id = quiz_json["course"]
        self.grade = float(quiz_json["grade"])

    def get_id(self):
        return self.id

    def get_course_id(self):
        return self.course_id

    def get_grade(self):
        return self.grade

    def __str__(self):
        return f"{self.course_id}: quiz_id={self.id} -> grade: {self.grade}"

    def __repr__(self):
        return f'ApiExam(quiz_json={{"id": {self.id}, "course": {self.course_id}, "grade": {self.grade})}})'


class ApiExamResult:
    def __init__(self, exam_result_json):
        attempts = exam_result_json.get("attempts")
        if attempts is None or len(attempts) == 0:
            self.result = None
        else:
            self.result = float(exam_result_json.get("attempts")[0]["sumgrades"])

    def get_result(self):
        return self.result

    def __str__(self):
        return f"Result={self.result}"

    def __repr__(self):
        return f'ApiExamResult(exam_result_json={{"attempts: [{{"sumgrades": {self.result})}}]}})'


class EmptyApiExams:
    def get_all(self):
        return []

    def is_empty(self):
        return True


class ApiExams:
    def __init__(self, quizzes_json):
        quizzes = quizzes_json.get("quizzes", [])
        exam_keywords = ["lizenzprüfung", "exam"]

        def is_exam(quiz):
            return any(keyword in quiz["name"].lower() for keyword in exam_keywords)

        self.exams = [ApiExam(quiz) for quiz in quizzes if is_exam(quiz)]

    def get_all(self) -> list[ApiExam]:
        return self.exams

    def is_empty(self):
        return len(self.exams) == 0


class ApiParticipants:
    STUDENT_ROLE = 5

    def __init__(self, participants_json):
        all_students = [
            user
            for user in participants_json
            if any(role["roleid"] == self.STUDENT_ROLE for role in user["roles"])
        ]
        self.participants = []
        for current_participant in all_students:
            self.participants += [ApiUserInfo(current_participant)]

    def get_all(self) -> List[ApiUserInfo]:
        return self.participants


class ApiUpdateUser:
    def __init__(self, external_id, official_id, license_id):
        self.user_id = external_id
        self.license_number = official_id
        from officials.service.moodle.moodle_service import LicenseCalculator

        self.license_name = LicenseCalculator.get_license_name(license_id)

    def __repr__(self):
        return (
            f"ApiUpdateUser("
            f"external_id={self.user_id},"
            f"official_id={self.license_number}, "
            f"license_id={self.license_name})"
        )


class MoodleApiException(Exception):
    pass


class MoodleAuth:
    def __init__(self, auth_json):
        self.error = auth_json.get("error")
        if self.error is not None:
            raise MoodleApiException(
                _("officials.moodle.api_error") % {"error": self.error}
            )


def _moodle_date(timestamp) -> date | None:
    """Moodle sends 0 for "no date"."""
    if not timestamp:
        return None
    return datetime.fromtimestamp(timestamp, tz=MOODLE_TIME_ZONE).date()


# One-day courses have no enddate in Moodle; their day is only in the name.
COURSE_DATE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})")
SHORT_COURSE_DATE = re.compile(r"(\d{2})\.(\d{2})\.(\d{2})")


def _parse_course_date(text, pattern, two_digit_year=False) -> date | None:
    match = pattern.search(text or "")
    if match is None:
        return None
    day, month, year = (int(part) for part in match.groups())
    if two_digit_year:
        year += 2000
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _course_day_from_name(fullname, shortname) -> date | None:
    return (
        _parse_course_date(fullname, COURSE_DATE)
        or _parse_course_date(shortname, COURSE_DATE)
        or _parse_course_date(shortname, SHORT_COURSE_DATE, two_digit_year=True)
    )


@dataclass(frozen=True)
class LicenseCourse:
    course_id: int
    name: str
    license_level: str
    start_date: date | None
    end_date: date | None

    @property
    def course_day(self) -> date | None:
        return self.end_date or self.start_date


class MoodleApi:
    # Moodle webservice calls are made while rendering user-facing pages, so a
    # hanging upstream must fail fast instead of blocking a request until the
    # reverse proxy times out (nginx defaults to 60s -> HTTP 504).
    REQUEST_TIMEOUT = 10
    # `core_user_get_users_by_field` accepts several ids per call; chunk them so
    # neither the request payload nor the response gets unreasonably large.
    USER_INFO_BATCH_SIZE = 100

    def __init__(self, read_only: bool = False):
        # The default stays write-capable: the Moodle Report updates users.
        self.read_only = read_only
        self.moodle_url = (
            f"{settings.MOODLE_URL}/webservice/rest/server.php"
            f"?wstoken={settings.MOODLE_WSTOKEN}&moodlewsrestformat=json"
        )

    def __str__(self):
        return f"{settings.MOODLE_URL}"

    def confirm_user_auth(self, username, password):
        if self.read_only:
            raise MoodleApiException(
                gettext("Nur-Lese-Modus: Anmeldung ist nicht erlaubt")
            )
        return MoodleAuth(
            requests.get(
                f"{settings.MOODLE_URL}/login/token.php",
                {
                    "username": username,
                    "password": password,
                    "service": "moodle_mobile_app",
                },
                timeout=self.REQUEST_TIMEOUT,
            ).json()
        )

    def get_courses(self, ids: str = None, ignore_year: bool = False) -> ApiCourses:
        if ids is None:
            return ApiCourses(
                self._send_request("&wsfunction=core_course_get_courses_by_field"),
                ignore_year,
            )
        return ApiCourses(
            self._send_request(
                f"&wsfunction=core_course_get_courses_by_field&field=ids&value={ids}"
            ),
            ignore_year,
        )

    def get_participants_for_course(self, course_id: int) -> ApiParticipants:
        return ApiParticipants(
            self._send_request(
                f"&wsfunction=core_enrol_get_enrolled_users&courseid={course_id}"
            )
        )

    def get_exams_for_course(self, course_id: int) -> ApiExams:
        return ApiExams(
            self._send_request(
                f"&wsfunction=mod_quiz_get_quizzes_by_courses&courseids[0]={course_id}"
            )
        )

    def get_user_result_for_exam(self, user_id: int, exam_id: int) -> ApiExamResult:
        return ApiExamResult(
            self._send_request(
                f"&wsfunction=mod_quiz_get_user_attempts&quizid={exam_id}&userid={user_id}"
            )
        )

    def get_user_info_by_id(self, user_id) -> ApiUserInfo:
        return self._get_user_info_by("id", user_id)

    def get_user_info_by_username(self, username) -> ApiUserInfo:
        return self._get_user_info_by("username", username)

    def get_user_info_by_email(self, email) -> ApiUserInfo:
        return self._get_user_info_by("email", email)

    def _get_user_info_by(self, fieldname, value) -> ApiUserInfo:
        return ApiUserInfo(
            self._send_request(
                f"&wsfunction=core_user_get_users_by_field&field={fieldname}&values[0]={value}"
            )
        )

    def get_user_infos_by_ids(self, user_ids) -> dict:
        """Fetch many users in a handful of calls instead of one call per id.

        Returns a mapping of ``str(external_id) -> ApiUserInfo``. Ids Moodle
        does not know are simply missing from the mapping. Values are sent as
        a POST body, so a few hundred ids cannot overflow the URL length limit.
        """
        unique_ids = list(
            dict.fromkeys(
                str(user_id)
                for user_id in user_ids
                if user_id is not None and str(user_id).strip() != ""
            )
        )
        user_infos = {}
        for start in range(0, len(unique_ids), self.USER_INFO_BATCH_SIZE):
            batch = unique_ids[start : start + self.USER_INFO_BATCH_SIZE]
            try:
                raw_users = self._send_request(
                    "&wsfunction=core_user_get_users_by_field&field=id",
                    data=[
                        (f"values[{index}]", user_id)
                        for index, user_id in enumerate(batch)
                    ],
                )
            except (requests.RequestException, ValueError) as error:
                # A Moodle outage or a non-JSON page must not break the list or
                # the CSV that only wants e-mails; the type name is safe to log,
                # the message holds the URL with the token.
                logger.warning("Moodle user lookup failed: %s", type(error).__name__)
                return {}
            if not isinstance(raw_users, list):
                # Moodle answers with an error object (invalid token, disabled
                # webservice, maintenance) instead of a list. Degrade to "no
                # e-mails" - as the single-user lookup always did - instead of
                # blowing up the page that renders this list.
                logger.warning(
                    "Moodle user lookup returned no user list: %s",
                    (
                        raw_users.get("errorcode")
                        if isinstance(raw_users, dict)
                        else type(raw_users).__name__
                    ),
                )
                return {}
            for raw_user in raw_users:
                user_info = ApiUserInfo(raw_user)
                user_infos[str(user_info.get_id())] = user_info
        return user_infos

    def list_license_courses(self, year: int, today: date) -> list[LicenseCourse]:
        """The F1-F4 courses held in ``year``. Raises ``MoodleApiException``."""
        payload = self.read("&wsfunction=core_course_get_courses_by_field")
        courses = []
        for raw in payload.get("courses", []):
            if not (isinstance(raw, dict) and "id" in raw and "fullname" in raw):
                raise MoodleApiException(gettext("unerwartete Antwort"))
            always = raw["id"] == ALWAYS_RELEVANT_COURSE_ID
            license_id = (
                LicenseStrategy.F1_LICENSE
                if always
                else CATEGORY_LICENSE_MAP.get(raw.get("categoryid"))
            )
            if license_id is None:
                continue
            start_date = _moodle_date(raw.get("startdate"))
            # Moodle sends enddate 0 for one-day courses; the day is in the name.
            end_date = _moodle_date(raw.get("enddate")) or _course_day_from_name(
                raw.get("fullname"), raw.get("shortname")
            )
            course = LicenseCourse(
                course_id=raw["id"],
                name=raw["fullname"],
                license_level=LicenseCalculator.get_license_name(license_id),
                start_date=start_date,
                end_date=end_date,
            )
            held_in_year = course.course_day and course.course_day.year == year
            if held_in_year or (always and year == today.year):
                courses.append(course)
        return courses

    def get_course_student_ids(self, course_id: int) -> list[str]:
        """Distinct ids of the students, asking Moodle for nothing but id and role."""
        participants = self.read(
            "&wsfunction=core_enrol_get_enrolled_users",
            data={
                "courseid": course_id,
                "options[0][name]": "userfields",
                "options[0][value]": "id,roles",
            },
        )
        # Without the right to see roles every participant would look like a
        # non-student, and a sync would then delete the stored sign-ups.
        # Roles for some participants only (e.g. the teacher's) would drop the
        # students silently, so a missing "roles" key refuses the course too.
        if participants and (
            not any(user.get("roles") for user in participants)
            or any("roles" not in user for user in participants)
        ):
            raise MoodleApiException(gettext("keine Rollen geliefert"))
        return list(
            dict.fromkeys(
                str(user["id"])
                for user in participants
                if any(
                    role["roleid"] == ApiParticipants.STUDENT_ROLE
                    for role in user.get("roles", [])
                )
            )
        )

    def read(self, additional_params, data=None) -> dict | list:
        """``_send_request`` that fails loudly and never repeats the URL.

        The token is part of the URL, and ``requests`` puts the URL into its
        error messages, hence ``from None``.
        """
        try:
            payload = self._send_request(additional_params, data=data)
        except (requests.RequestException, ValueError) as error:
            raise MoodleApiException(type(error).__name__) from None
        if isinstance(payload, dict) and (
            "exception" in payload or "errorcode" in payload
        ):
            raise MoodleApiException(payload.get("errorcode", "unknown"))
        return payload

    def update_user(self, api_user: ApiUpdateUser):
        # The licence report ignored Moodle error payloads before MAL-3242
        # (it reports the participant either way); keep that behaviour so one
        # rejected profile does not abort the whole thread-pooled report.
        self._update_custom_fields(
            api_user.user_id,
            [
                ("Lizenznummer", api_user.license_number),
                ("Lizenzstufe", api_user.license_name),
            ],
            check_errors=False,
        )

    def update_user_team(self, external_id, team_description, team_id):
        """Write ``teamname``/``teamid`` and raise on a Moodle error payload."""
        self._update_custom_fields(
            external_id,
            [("teamname", team_description), ("teamid", str(team_id))],
        )

    def _update_custom_fields(self, external_id, fields, *, check_errors=True):
        params = [
            ("wsfunction", "core_user_update_users"),
            ("users[0][id]", str(external_id)),
        ]
        for index, (name, value) in enumerate(fields):
            params.append((f"users[0][customfields][{index}][type]", name))
            params.append((f"users[0][customfields][{index}][value]", str(value)))
        # urlencode encodes spaces, umlauts and '&' in team descriptions safely.
        query = f"&{urlencode(params)}"
        if not check_errors:
            return self._send_request(query)
        return self._write(query)

    def _write(self, additional_params):
        """A write that fails loudly without repeating the token/URL."""
        try:
            payload = self._send_request(additional_params)
        except (RequestsRequestException, ValueError) as error:
            raise MoodleApiException(type(error).__name__) from None
        if isinstance(payload, dict) and (
            "exception" in payload or "errorcode" in payload
        ):
            raise MoodleApiException(payload.get("errorcode", "unknown"))
        return payload

    @staticmethod
    def _data_has_wsfunction(data) -> bool:
        """Whether the POST body carries a wsfunction of its own."""
        if not data:
            return False
        if isinstance(data, bytes):
            data = data.decode(errors="ignore")
        if isinstance(data, str):
            data = parse_qs(data)
        keys = data if isinstance(data, dict) else [key for key, _ in data]
        return any(
            (key.decode(errors="ignore") if isinstance(key, bytes) else str(key))
            .strip()
            .startswith("wsfunction")
            for key in keys
        )

    def _ensure_read_only(self, additional_params, data=None) -> None:
        """Refuse anything but the four reads before a request is made.

        Exactly one wsfunction is required: PHP uses the last of duplicate
        query keys, so checking only the first would be a bypass. The message
        names only the function: the token is part of the URL and must never
        end up in an exception that is shown or logged.
        """
        functions = parse_qs((additional_params or "").lstrip("&")).get(
            "wsfunction", []
        )
        function = functions[0] if len(functions) == 1 else None
        if function not in READ_ONLY_FUNCTIONS or self._data_has_wsfunction(data):
            raise MoodleApiException(
                gettext("Nur-Lese-Modus: Moodle-Funktion nicht erlaubt: %(function)s")
                % {"function": function or gettext("fehlt")}
            )

    def _send_request(self, additional_params, data=None) -> dict | list:
        """Moodle answers with a list for most getters, a dict for single objects."""
        if self.read_only:
            self._ensure_read_only(additional_params, data)
        url = f"{self.moodle_url}{additional_params}"
        if data is None:
            return requests.get(url, timeout=self.REQUEST_TIMEOUT).json()
        return requests.post(url, data=data, timeout=self.REQUEST_TIMEOUT).json()
