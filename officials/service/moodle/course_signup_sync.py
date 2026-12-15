"""Copy the sign-ups of one year's license courses from Moodle.

Moodle is only read: officials, license history and Moodle profiles stay as they
are (writing those is the Moodle Report's job).
"""

import logging
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import date

from django.db import DatabaseError, transaction
from django.utils import timezone
from django.utils.translation import gettext

from officials.models import MoodleCourseSignup, Official
from officials.service.moodle.moodle_api import (
    LicenseCourse,
    MoodleApi,
    MoodleApiException,
)

logger = logging.getLogger(__name__)

MAX_PARALLEL_COURSES = 10
# nginx gives up after 60 s and listing the courses may already take 10 of them
TIME_BUDGET_SECONDS = 45


@dataclass(frozen=True)
class FailedCourse:
    course_id: int
    name: str
    reason: str


@dataclass(frozen=True)
class SyncResult:
    courses_synced: int
    signups_stored: int
    unmatched_signups: int
    failed_courses: list[FailedCourse]


def sync_course_signups(
    year: int,
    *,
    api: MoodleApi | None = None,
    today: date | None = None,
    time_budget: float = TIME_BUDGET_SECONDS,
) -> SyncResult:
    """Raises ``MoodleApiException``, changing nothing, if no courses can be listed."""
    # The staging token is not read-only at Moodle level, so the sync enforces
    # it client-side.
    api = api or MoodleApi(read_only=True)
    courses = api.list_license_courses(year, today or date.today())
    if not courses:
        # A token that cannot see hidden courses looks the same: say so
        # instead of reporting a green, empty sync.
        raise MoodleApiException(
            gettext("keine Lizenzlehrgänge für %(year)s gefunden") % {"year": year}
        )

    # Only Moodle is asked in the threads; the database is written here.
    executor = ThreadPoolExecutor(max_workers=MAX_PARALLEL_COURSES)
    requests_by_course = [
        (course, executor.submit(api.get_course_student_ids, course.course_id))
        for course in courses
    ]
    wait([future for _, future in requests_by_course], timeout=time_budget)
    finished = {future for _, future in requests_by_course if future.done()}
    executor.shutdown(wait=False, cancel_futures=True)

    synced_at = timezone.now()
    stored_ids: list[str] = []
    failed: list[FailedCourse] = []
    for course, future in requests_by_course:
        reason = _failure(future) if future in finished else gettext("Zeitlimit")
        if reason:
            failed.append(FailedCourse(course.course_id, course.name, reason))
            continue
        student_ids = future.result()
        try:
            _replace_signups(course, student_ids, synced_at)
        except DatabaseError as error:
            # e.g. a deadlock with a second sync; this course's rows are unchanged
            logger.warning("Storing course sign-ups failed: %s", type(error).__name__)
            failed.append(
                FailedCourse(course.course_id, course.name, gettext("Datenbankfehler"))
            )
            continue
        stored_ids += student_ids

    return SyncResult(
        courses_synced=len(courses) - len(failed),
        signups_stored=len(stored_ids),
        unmatched_signups=_count_unmatched(stored_ids),
        failed_courses=failed,
    )


def _failure(future) -> str | None:
    error = future.exception()
    if error is None:
        return None
    if isinstance(error, MoodleApiException):
        return str(error)
    logger.warning("Moodle course sync failed for a course: %s", type(error).__name__)
    return type(error).__name__


def _replace_signups(course: LicenseCourse, student_ids, synced_at) -> None:
    with transaction.atomic():
        MoodleCourseSignup.objects.filter(course_id=course.course_id).delete()
        MoodleCourseSignup.objects.bulk_create(
            MoodleCourseSignup(
                external_id=external_id,
                course_id=course.course_id,
                course_name=course.name,
                license_level=course.license_level,
                course_start_date=course.start_date,
                course_end_date=course.end_date,
                synced_at=synced_at,
            )
            for external_id in student_ids
        )


def _count_unmatched(external_ids: list[str]) -> int:
    if not external_ids:
        return 0
    known = set(
        Official.objects.filter(external_id__in=external_ids).values_list(
            "external_id", flat=True
        )
    )
    return sum(1 for external_id in external_ids if external_id not in known)
