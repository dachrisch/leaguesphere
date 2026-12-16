"""Ask the configured Moodle what the course sync relies on. Reads only.

Prints structure, never a participant's values or the token.
"""

from datetime import date

from django.core.management import BaseCommand, CommandError

from officials.service.moodle.moodle_api import (
    ALWAYS_RELEVANT_COURSE_ID,
    CATEGORY_LICENSE_MAP,
    MoodleApi,
    MoodleApiException,
    _course_day_from_name,
    _moodle_date,
)

PARTICIPANTS = "&wsfunction=core_enrol_get_enrolled_users"


class Command(BaseCommand):
    help = "Read-only check of what Moodle offers for the course sign-up sync"

    def add_arguments(self, parser):
        parser.add_argument("--course", type=int, help="course to look into")

    def handle(self, *args, **options):
        api = MoodleApi(read_only=True)
        # The staging token may not be allowed to call site_info; the course
        # and participant reads still work, so this must not abort the probe.
        try:
            self._site_info(api)
        except MoodleApiException as error:
            self.stdout.write(f"site info: unavailable ({error})")
        try:
            courses = api.read("&wsfunction=core_course_get_courses_by_field")
        except MoodleApiException as error:
            raise CommandError(f"Moodle: {error}") from None
        courses = courses.get("courses", [])
        self.stdout.write(f"courses: {len(courses)}")
        for course in courses:
            self.stdout.write(
                f"  {course['id']} category={course.get('categoryid')} "
                f"visible={course.get('visible')} "
                f"start={_moodle_date(course.get('startdate'))} "
                f"end={_moodle_date(course.get('enddate'))}"
            )
        course_id = options["course"] or _latest_license_course(courses)
        if course_id is None:
            self.stdout.write("no license course to look into")
            return
        try:
            self._course(api, course_id)
        except MoodleApiException as error:
            self.stdout.write(f"course {course_id}: {error}")

    def _site_info(self, api):
        info = api.read("&wsfunction=core_webservice_get_site_info")
        self.stdout.write(f"release: {info.get('release')}")
        self.stdout.write("allowed functions:")
        for function in info.get("functions", []):
            self.stdout.write(f"  {function['name']}")

    def _course(self, api, course_id):
        # first exactly what the sync asks for, then every field name
        minimal = api.read(
            PARTICIPANTS,
            data={
                "courseid": course_id,
                "options[0][name]": "userfields",
                "options[0][value]": "id,roles",
            },
        )
        full = api.read(PARTICIPANTS, data={"courseid": course_id})
        fields = sorted({key for user in full for key in user})
        has_roles = any(user.get("roles") for user in minimal)
        self.stdout.write(f"course {course_id}")
        self.stdout.write(f"participants: {len(minimal)}")
        # A lower number above would mean Moodle drops users from the narrow
        # request, and the sync would delete their sign-ups.
        self.stdout.write(f"participants without the userfields limit: {len(full)}")
        self.stdout.write(f"roles returned: {'yes' if has_roles else 'no'}")
        self.stdout.write(f"fields: {', '.join(fields)}")


def _latest_license_course(courses) -> int | None:
    licensed = [
        c
        for c in courses
        if c.get("categoryid") in CATEGORY_LICENSE_MAP
        or c.get("id") == ALWAYS_RELEVANT_COURSE_ID
    ]
    if not licensed:
        return None
    return max(licensed, key=_course_sort_day)["id"]


def _course_sort_day(course) -> date:
    """The day a course is held, also when Moodle sends no enddate."""
    return (
        _moodle_date(course.get("enddate"))
        or _course_day_from_name(course.get("fullname"), course.get("shortname"))
        or _moodle_date(course.get("startdate"))
        or date.min
    )
