"""The Landesverband list with the Moodle course sign-ups of its officials."""

from datetime import date, datetime

from django.db.models import Max, Q, QuerySet
from django.db.models.functions import Coalesce

from officials.api.serializers import prefetch_official_license_history
from officials.models import MoodleCourseSignup, Official, OfficialLicenseHistory


def association_officials(abbr: str, year: int) -> QuerySet:
    """The association's officials with a licence from the last or this season."""
    valid_licenses = OfficialLicenseHistory.objects.filter(
        created_at__gt=f"{year - 1}-04-01"
    ).exclude(license__id=4)
    officials_with_valid_licenses = valid_licenses.values("official").distinct()
    return (
        Official.objects.filter(
            Q(
                id__in=officials_with_valid_licenses,
                team__association__abbr=abbr,
            )
            | Q(
                id__in=officials_with_valid_licenses,
                team=Official.OHNE_TEAM_ID,
                association__abbr=abbr,
            )
        )
        .select_related("team__association", "association")
        .prefetch_related(prefetch_official_license_history())
        .order_by("team__description", "last_name")
    )


def upcoming_signups_by_external_id(
    external_ids: list[str], today: date
) -> dict[str, list[MoodleCourseSignup]]:
    """Sign-ups for courses held today or later, the next one first."""
    signups: dict[str, list[MoodleCourseSignup]] = {}
    for signup in (
        MoodleCourseSignup.objects.filter(external_id__in=external_ids)
        .annotate(day=Coalesce("course_end_date", "course_start_date"))
        .filter(day__gte=today)
        .order_by("day", "course_name", "pk")
    ):
        signups.setdefault(signup.external_id, []).append(signup)
    return signups


def add_course_signups(rows, officials, today: date) -> None:
    """Put ``courses`` on each serialized official, with one query for all."""
    external_ids = {official.pk: official.external_id for official in officials}
    signups = upcoming_signups_by_external_id(
        [value for value in external_ids.values() if value], today
    )
    for row in rows:
        row["courses"] = signups.get(external_ids[row["id"]], [])


def add_team_ids(rows, officials) -> None:
    """Put ``team_id`` on each serialized official, to link the team's page.

    ``None`` for the "Ohne Team" placeholder, which is no page worth linking.
    """
    team_ids = {official.pk: official.team_id for official in officials}
    for row in rows:
        team_id = team_ids[row["id"]]
        row["team_id"] = None if team_id == Official.OHNE_TEAM_ID else team_id


def last_course_sync(today: date) -> datetime | None:
    """When the courses still to come were last synced.

    Counts only courses held today or later, so a catch-up sync of an old year
    does not refresh the date shown next to the next course.
    """
    return (
        MoodleCourseSignup.objects.annotate(
            day=Coalesce("course_end_date", "course_start_date")
        )
        .filter(day__gte=today)
        .aggregate(last=Max("synced_at"))["last"]
    )
