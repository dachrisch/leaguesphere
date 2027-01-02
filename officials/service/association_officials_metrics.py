"""Association officials aggregates: registered ∪ deployed (#3564)."""

import datetime
import re

from django.db.models import Q
from django.utils import timezone

from gamedays.models import SeasonLeagueTeam
from officials.api.serializers import prefetch_official_license_history
from officials.models import Official, OfficialLicenseHistory
from officials.service.license_validity import is_valid_on

_LICENSE_RE = re.compile(r"^(F[1-4])\b")
LICENSE_LEVELS = ("F1", "F2", "F3", "F4")


def _owned_league_team_ids(association, year):
    return SeasonLeagueTeam.objects.filter(
        league__association=association, season__slug__contains=str(year)
    ).values("teams__pk")


def _registered_q(association):
    return (
        Q(association=association)
        | Q(team__association=association)
        | Q(team__club__association=association)
    )


def _licences_by_official(officials):
    ids = [official.pk for official in officials]
    if not ids:
        return {}
    result = {pk: [] for pk in ids}
    for official_id, name, created in OfficialLicenseHistory.objects.filter(
        official_id__in=ids
    ).values_list("official_id", "license__name", "created_at"):
        match = _LICENSE_RE.match(name or "")
        if match:
            result[official_id].append((match.group(1), created))
    return result


def association_officials_queryset(
    association, year, *, license_filter="valid", today=None
):
    """Registered officials of the association plus deployed league officials.

    ``license_filter='valid'`` keeps officials with a currently valid F1-F4
    licence (the default); ``'all'`` widens to everyone in the union and
    ``'unlicensed'`` keeps only those without a valid licence.
    """
    today = today or timezone.localdate()
    try:
        year = int(year)
    except (TypeError, ValueError):
        year = today.year
    deployed = _owned_league_team_ids(association, year)
    officials = (
        Official.objects.filter(
            _registered_q(association)
            | Q(pk__in=Official.objects.filter(team_id__in=deployed))
        )
        .select_related("team", "team__association", "team__club", "association")
        .prefetch_related(prefetch_official_license_history())
        .distinct()
    )
    if license_filter == "all":
        return officials.order_by("last_name", "first_name", "pk")
    valid_ids = set()
    rows = OfficialLicenseHistory.objects.filter(official__in=officials).values_list(
        "official_id", "license__name", "created_at"
    )
    for official_id, name, created in rows:
        if _LICENSE_RE.match(name or "") and is_valid_on(created, today):
            valid_ids.add(official_id)
    if license_filter == "unlicensed":
        return officials.exclude(pk__in=valid_ids).order_by(
            "last_name", "first_name", "pk"
        )
    return officials.filter(pk__in=valid_ids).order_by("last_name", "first_name", "pk")


def association_license_breakdown(association, year, *, today=None):
    """Counts of Gesamt/F1-F4/ohne Lizenz over the association's officials."""
    today = today or timezone.localdate()
    officials = association_officials_queryset(
        association, year, license_filter="all", today=today
    )
    rows = _licences_by_official(officials)
    counts = {level: 0 for level in LICENSE_LEVELS}
    no_license = 0
    total = 0
    for official in officials:
        total += 1
        current = []
        for level, created in rows.get(official.pk, ()):
            if is_valid_on(created, today):
                current.append((LICENSE_LEVELS.index(level), level))
        if current:
            current.sort()
            counts[current[0][1]] += 1
        else:
            no_license += 1
    return {
        "total": total,
        **counts,
        "no_license": no_license,
    }
