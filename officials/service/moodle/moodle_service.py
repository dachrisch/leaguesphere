import concurrent
import math
import threading
from concurrent.futures import ThreadPoolExecutor
from time import time
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.db import connections
from django.db.models import QuerySet
from django.utils.translation import gettext as _

from gamedays.models import Association, Team
from gamedays.service.team_name_history import find_team_by_description
from officials.models import OfficialLicenseHistory, Official
from officials.service.boff_license_calculation import (
    LicenseCalculator,
)
from officials.service.moodle.moodle_api import (
    MoodleApi,
    ApiUserInfo,
    ApiCourses,
    ApiParticipants,
    ApiUpdateUser,
    ApiCourse,
    FieldNotFoundException,
    EmptyApiExams,
    ApiExam,
)
from officials.service.moodle.team_writeback import SYNCED, sync_team_to_moodle

_UNSET = object()

MOODLE_EMAIL_CACHE_TTL = 15 * 60
MOODLE_EMAIL_CACHE_KEY_PREFIX = "officials:moodle-email:"


def moodle_email_cache_key(external_id) -> str:
    return f"{MOODLE_EMAIL_CACHE_KEY_PREFIX}{external_id}"


def measure_execution_time(func):
    def wrapper(*args, **kwargs):
        start_time = time()
        result = func(*args, **kwargs)
        end_time = time()
        execution_time = end_time - start_time
        minutes = int(execution_time // 60)
        seconds = int(execution_time % 60)
        formatted_time = f"{minutes:02d}:{seconds:02d}"
        return result, formatted_time

    return wrapper


class MoodleService:
    MOODLE_PROFILE = "/user/profile.php"
    MOODLE_COURSE = "/course/edit.php"

    def __init__(self):
        self.moodle_api = MoodleApi()
        self.license_history: QuerySet[OfficialLicenseHistory] = (
            OfficialLicenseHistory.objects.none()
        )
        self.license_calculator = LicenseCalculator()
        self.exams = EmptyApiExams()
        self._thread_local = threading.local()

    def set_exams(self, exams):
        self._thread_local.exams = exams

    def get_exams(self):
        return getattr(self._thread_local, "exams", EmptyApiExams())

    def get_all_users_for_course(self, course_id) -> list[Any]:
        participants: ApiParticipants = self.moodle_api.get_participants_for_course(
            course_id
        )
        participants_ids = []
        for current_participant in participants.get_all():
            participants_ids += [current_participant.get_id()]
        return participants_ids

    def get_course_by_id(self, course_id) -> ApiCourse:
        return self.moodle_api.get_courses(course_id).get_all()[0]

    @measure_execution_time
    def update_licenses(self, course_ids: str = None, ignore_year=False):
        courses: ApiCourses = self.moodle_api.get_courses(course_ids, ignore_year)
        missing_team_names = set()
        result_list = []
        missed_officials_list = []
        team_writeback_issues = []
        with ThreadPoolExecutor(max_workers=10) as executor:
            # Submit each course update task to the thread pool
            futures = {
                executor.submit(
                    self.get_participants_from_course, current_course
                ): current_course
                for current_course in courses.get_all()
            }

            for future in concurrent.futures.as_completed(futures):
                team_name_set, missed_official, course_result = future.result()
                missing_team_names.update(team_name_set)
                missed_officials_list += missed_official
                result_list += [course_result]
                team_writeback_issues += course_result.get("team_writeback_issues", [])
        connections.close_all()

        missed_officials_messages = [item["message"] for item in missed_officials_list]
        missed_officials_ids = [item["id"] for item in missed_officials_list]

        return {
            "items_result_list": len(result_list),
            "items_missed_officials": len(missed_officials_list),
            "result_list": result_list,
            "missed_officials": missed_officials_messages,
            "missed_officials_as_user_id": missed_officials_ids,
            "missing_team_names": sorted(missing_team_names),
            "team_writeback_issues": team_writeback_issues,
        }

    def get_participants_from_course(self, course: ApiCourse):
        self._thread_local.team_writeback_issues = []
        result = self.get_participants_from_course_with_time_measure(course)
        team_name_set, missed_official, officials, skip_reason = result[0]
        formatted_time = result[1]
        course_result = {
            "course": self._get_ahref_for_course(course.get_id(), course.get_name()),
            "execution_time": formatted_time,
            "officials_count": len(officials),
            "officials": officials,
        }
        if skip_reason:
            course_result["info"] = skip_reason
        issues = self._thread_local.team_writeback_issues
        if issues:
            course_result["team_writeback_issues"] = issues
        return team_name_set, missed_official, course_result

    @measure_execution_time
    def get_participants_from_course_with_time_measure(self, course: ApiCourse):
        if not course.is_relevant():
            return (
                set(),
                [],
                [],
                _("officials.moodle.course_not_relevant")
                % {
                    "end_date": course.end_date,
                    "license": LicenseCalculator.get_license_name(
                        course.get_license_id()
                    ),
                },
            )
        self.license_history = OfficialLicenseHistory.objects.filter(
            created_at__year=course.get_year()
        )
        exams = self.moodle_api.get_exams_for_course(course.get_id())
        if exams.is_empty():
            return (
                set(),
                [],
                [],
                _("officials.moodle.no_quiz"),
            )
        self.set_exams(exams)
        missing_teams_list, missed_officials_list, result_list = (
            self.get_participants_from_relevant_course(course)
        )
        return missing_teams_list, missed_officials_list, result_list, None

    def get_participants_from_relevant_course(self, course):
        participants: ApiParticipants = self.moodle_api.get_participants_for_course(
            course.get_id()
        )
        result_list = []
        missed_officials_list = []
        missing_teams_list = set()
        for current_participant in participants.get_all():
            team_name, missed_official, official = self.get_info_of_user_with_result(
                course, current_participant
            )
            if team_name is not None:
                missing_teams_list.add(team_name)
            missed_officials_list += missed_official
            result_list += official

        return missing_teams_list, missed_officials_list, result_list

    def get_info_of_user_with_result(self, course: ApiCourse, user_info: ApiUserInfo):
        existing = self._get_first(
            Official.objects.filter(external_id=user_info.get_id())
        )
        has_local_team = bool(
            existing is not None and existing.team_id != Official.OHNE_TEAM_ID
        )
        team_description = None
        try:
            team_description = user_info.get_team()
        except FieldNotFoundException as exception:
            if not has_local_team:
                missed_officials = [
                    {
                        "id": user_info.id,
                        "message": f"ERROR --- XXX -> {self._get_ahref_for_course(course.get_id())}: {self._get_ahref_for_moodle_profile(user_info.id)} - {user_info.get_last_name()} "
                        f"-> {exception}",
                    }
                ]
                return None, missed_officials, []
        if not has_local_team:
            team: Team = find_team_by_description(team_description)
            if team is None:
                missed_officials = [
                    {
                        "id": user_info.id,
                        "message": f"{self._get_ahref_for_moodle_profile(course.get_id())}: {self._get_ahref_for_moodle_profile(user_info.id)} - {user_info.get_last_name()} "
                        f"{_('officials.moodle.missing_team') % {'team': team_description}}",
                    }
                ]
                return team_description, missed_officials, []
        try:
            official = self.create_new_or_update_existing_official(
                user_info, existing=existing
            )
        except Association.DoesNotExist:
            missed_officials = [
                {
                    "id": user_info.id,
                    "message": f"{self._get_ahref_for_moodle_profile(course.get_id())}: {self._get_ahref_for_moodle_profile(user_info.id)} - {user_info.get_last_name()} "
                    f"{_('officials.moodle.association_not_found') % {'association': user_info.get_association()}}",
                }
            ]
            return team_description, missed_officials, []

        license_history = self.create_new_or_update_license_history(
            official, course, user_info
        )
        return (
            None,
            [],
            [
                f"{'XXX / ' if license_history is None else str(license_history.result) + '% / '}{self._get_ahref_for_moodle_profile(official.external_id, str(official))} / {_('officials.moodle.license_label')}: {self._get_ahref_for_profile(official.pk)}"
            ],
        )

    def create_new_or_update_license_history(
        self, official, course: ApiCourse, participant: ApiUserInfo
    ) -> OfficialLicenseHistory | None:
        result = None
        exams = self.get_exams()
        exam: ApiExam
        for exam in exams.get_all():
            exam_result = self.moodle_api.get_user_result_for_exam(
                participant.get_id(), exam.get_id()
            )
            if exam_result.get_result():
                result = int(
                    math.ceil(exam_result.get_result() / exam.get_grade() * 100)
                )
                break
        if result is None:
            return None
        calculated_license_id = self.license_calculator.calculate(
            course.get_license_id(), result
        )
        license_history_to_update: OfficialLicenseHistory = self._get_first(
            self.license_history.filter(
                official=official,
                created_at__year=course.get_year(),
                license_id=calculated_license_id,
            )
        )
        if license_history_to_update is not None:
            if license_history_to_update.result < result:
                license_history_to_update.result = result
        else:
            license_history_to_update = self.create_new_license_history(
                course, official, result
            )
        license_history_to_update.save()
        api_user = ApiUpdateUser(
            official.external_id, official.pk, license_history_to_update.license_id
        )
        self.moodle_api.update_user(api_user)
        return license_history_to_update

    def create_new_or_update_existing_official(
        self, user_info, existing=_UNSET
    ) -> Official:
        official = existing
        if official is _UNSET:
            official = self._get_first(
                Official.objects.filter(external_id=user_info.get_id())
            )
        is_new = official is None
        has_local_team = not is_new and official.team_id != Official.OHNE_TEAM_ID
        if is_new:
            official = Official()
            official.external_id = user_info.get_id()
        if not has_local_team:
            # Current Team.description wins; a former name stays a matching
            # alias during the Moodle key migration (#3266).
            team = find_team_by_description(user_info.get_team())
            if team is None:
                raise Team.DoesNotExist("Team matching query does not exist.")
            official.team = team
        official.first_name = user_info.get_first_name()
        official.last_name = user_info.get_last_name()
        if user_info.whistle_for_association():
            official.association = Association.objects.get(
                name=user_info.get_association()
            )
        official.save()
        if self._team_mismatch(official, user_info):
            outcome = sync_team_to_moodle(official, api=self.moodle_api)
            if outcome.status != SYNCED:
                self._thread_local.team_writeback_issues = [
                    *getattr(self._thread_local, "team_writeback_issues", []),
                    {
                        "official_id": official.pk,
                        "status": outcome.status,
                        "error": outcome.error,
                    },
                ]
        return official

    def _team_mismatch(self, official: Official, user_info: ApiUserInfo) -> bool:
        """Whether Moodle's teamname/teamid differs from LeagueSphere's team."""
        try:
            moodle_team = user_info.get_team()
            moodle_team_id = user_info.get_team_id()
        except FieldNotFoundException:
            return True
        return moodle_team != official.team.description or str(moodle_team_id) != str(
            official.team_id
        )

    def create_new_license_history(
        self, course, official, result
    ) -> OfficialLicenseHistory:
        license_id = self.license_calculator.calculate(course.get_license_id(), result)
        return OfficialLicenseHistory(
            created_at=course.get_date(),
            license_id=license_id,
            official=official,
            result=result,
        )

    # noinspection PyMethodMayBeStatic
    def _get_first(self, query_set: QuerySet):
        return query_set.first()

    def get_user_info_by(self, external_id) -> ApiUserInfo:
        return self.moodle_api.get_user_info_by_id(external_id)

    def get_user_emails_by_external_ids(self, external_ids) -> dict:
        """Resolve e-mails by external id, reusing short-lived cached values.

        Returns ``str(external_id) -> email`` for every id requested; ids Moodle
        does not know map to ``""``. Results (including the empty ones) are
        cached for ``MOODLE_EMAIL_CACHE_TTL`` so a page reload within that
        window costs no Moodle request at all.
        """
        unique_ids = list(
            dict.fromkeys(
                str(external_id)
                for external_id in external_ids
                if external_id not in (None, "")
            )
        )
        if not unique_ids:
            return {}

        cached_emails = cache.get_many(
            [moodle_email_cache_key(external_id) for external_id in unique_ids]
        )
        emails = {
            external_id: cached_emails[moodle_email_cache_key(external_id)]
            for external_id in unique_ids
            if moodle_email_cache_key(external_id) in cached_emails
        }
        missing_ids = [
            external_id for external_id in unique_ids if external_id not in emails
        ]
        if missing_ids:
            user_infos = self.moodle_api.get_user_infos_by_ids(missing_ids)
            fetched_emails = {
                external_id: (
                    user_infos[external_id].get_email()
                    if external_id in user_infos
                    else ""
                )
                for external_id in missing_ids
            }
            cache.set_many(
                {
                    moodle_email_cache_key(external_id): email
                    for external_id, email in fetched_emails.items()
                },
                MOODLE_EMAIL_CACHE_TTL,
            )
            emails.update(fetched_emails)
        return emails

    def login(self, username, password) -> int:
        self.moodle_api.confirm_user_auth(username, password)
        try:
            user = self.moodle_api.get_user_info_by_username(username)
        except IndexError:
            user = self.moodle_api.get_user_info_by_email(username)
        return Official.objects.get(external_id=user.get_id()).pk

    def _get_ahref(self, resource_id, path, text=None) -> str:
        text = text or resource_id
        return f'<a href="{settings.MOODLE_URL}{path}?id={resource_id}" target="_blank">{text}</a>'

    def _get_ahref_for_moodle_profile(self, resource_id, text=None) -> str:
        return self._get_ahref(resource_id, self.MOODLE_PROFILE, text)

    def _get_ahref_for_profile(self, resource_id) -> str:
        from officials.service.official_profile import official_profile_url

        return f'<a href="{official_profile_url(resource_id)}" target="_blank">{resource_id}</a>'

    def _get_ahref_for_course(self, resource_id, text=None) -> str:
        return self._get_ahref(resource_id, self.MOODLE_COURSE, text)
