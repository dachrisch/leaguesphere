"""Read-only, privacy-safe aggregation of Flag & Fun registrations (#3134).

Only whitelisted metadata recorded by ``gamedays.service.flagfun_events`` is
aggregated. The response never contains tournament names, comments, contact
names, team names or free-text names.

Response shape::

    {
      "eligible_teams": <int>,  # public teams (dummy placeholders excluded)
      "windows": {
        "7" | "30" | "90": {
          "events": {
            "created": <int>, "edited": <int>,
            "withdrawn": <int>, "blocked": <int>,
            "distinct_teams": <int>, "distinct_submitters": <int>
          },
          "withdrawal_rate": <float>,  # withdrawn / created * 100
          "adoption": {
            "teams_adopted": <int>,  # distinct teams with a created event
            "eligible_teams": <int>,
            "adoption_rate": <float>
          },
          "name_kinds": {
            "exact_existing": <int>,
            "variant_existing": <int>,
            "new": <int>
          },
          "variant_rate": <float>,
          "new_rate": <float>,
          "free_text": {
            "additional_teams_known": <int>,
            "additional_teams_free_text": <int>,
            "additional_referees_known": <int>,
            "additional_referees_free_text": <int>,
            "free_text_share": <float>
          },
          "lead_time": {
            "average_lead_days": <float>,
            "median_lead_days": <float | null>
          },
          "by_association": [
            {
              "association_id": <int>,
              "abbr": <str>,
              "name": <str>,
              "created": <int>,
              "edited": <int>,
              "withdrawn": <int>,
              "teams": <int>,
              "withdrawal_rate": <float>
            }
          ]
        }
      }
    }
"""

from datetime import timedelta

from django.db.models import Count
from django.utils import timezone
from django.utils.translation import gettext as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from core.authz.drf import CanPermission
from gamedays.models import Association, FlagFunEvent
from gamedays.service.club_visibility import public_teams
from gamedays.service.flagfun_events import (
    ACTION_CREATED,
    ACTION_EDITED,
    ACTION_WITHDRAWN,
    ALLOWED_NAME_KINDS,
    NAME_KIND_EXACT,
    NAME_KIND_NEW,
    NAME_KIND_VARIANT,
    OUTCOME_BLOCKED,
    OUTCOME_SUCCESS,
)
from journey.views import PERMISSION_DENIED_DETAIL

ALLOWED_WINDOWS = (7, 30, 90)


def _percentage(numerator, denominator):
    if not denominator:
        return 0.0
    return round(numerator / denominator * 100, 1)


def _parse_days(raw):
    if raw is None or raw == "":
        return list(ALLOWED_WINDOWS)
    try:
        parsed = [int(part.strip()) for part in str(raw).split(",") if part.strip()]
    except (TypeError, ValueError):
        raise ValueError("days") from None
    if not parsed or any(day not in ALLOWED_WINDOWS for day in parsed):
        raise ValueError("days")
    return list(dict.fromkeys(parsed))


def _median(values):
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return round(float(ordered[middle]), 1)
    return round((ordered[middle - 1] + ordered[middle]) / 2, 1)


def _metadata(row):
    value = row[2]
    return value if isinstance(value, dict) else {}


def _int_metadata(metadata, key):
    value = metadata.get(key)
    if type(value) is int:
        return value
    return None


def _window_report(events, eligible_teams, associations):
    created = 0
    edited = 0
    withdrawn = 0
    blocked = 0
    distinct_teams = set()
    distinct_submitters = set()
    adopted_teams = set()
    name_kinds = {
        NAME_KIND_EXACT: 0,
        NAME_KIND_VARIANT: 0,
        NAME_KIND_NEW: 0,
    }
    known_teams = 0
    free_teams = 0
    known_referees = 0
    free_referees = 0
    lead_days = []
    associations_seen = {}

    for row in events:
        action, outcome = row[0], row[1]
        metadata = _metadata(row)
        actor_user_id = row[3]
        if actor_user_id is not None:
            distinct_submitters.add(actor_user_id)
        team_id = _int_metadata(metadata, "team_id")
        if team_id is not None:
            distinct_teams.add(team_id)
        association_id = _int_metadata(metadata, "association_id")
        if outcome == OUTCOME_BLOCKED:
            blocked += 1
            continue
        if outcome != OUTCOME_SUCCESS:
            continue
        if action not in (ACTION_CREATED, ACTION_EDITED, ACTION_WITHDRAWN):
            continue
        assoc = None
        if association_id is not None:
            assoc = associations_seen.setdefault(
                association_id,
                {"created": 0, "edited": 0, "withdrawn": 0, "teams": set()},
            )
            if team_id is not None:
                assoc["teams"].add(team_id)
        if action == ACTION_CREATED:
            created += 1
            if team_id is not None:
                adopted_teams.add(team_id)
            if assoc is not None:
                assoc["created"] += 1
            kind = metadata.get("name_kind")
            if kind in ALLOWED_NAME_KINDS:
                name_kinds[kind] += 1
            known_teams += _int_metadata(metadata, "additional_teams_known") or 0
            free_teams += _int_metadata(metadata, "additional_teams_free_text") or 0
            known_referees += _int_metadata(metadata, "additional_referees_known") or 0
            free_referees += (
                _int_metadata(metadata, "additional_referees_free_text") or 0
            )
            days = _int_metadata(metadata, "lead_days")
            if days is not None:
                lead_days.append(days)
        elif action == ACTION_EDITED:
            edited += 1
            if assoc is not None:
                assoc["edited"] += 1
        else:
            withdrawn += 1
            if assoc is not None:
                assoc["withdrawn"] += 1

    classified_names = sum(name_kinds.values())
    free_total = free_teams + free_referees
    known_total = known_teams + known_referees
    by_association = []
    for association_id, counts in associations_seen.items():
        info = associations.get(association_id, {"abbr": "", "name": ""})
        by_association.append(
            {
                "association_id": association_id,
                "abbr": info["abbr"],
                "name": info["name"],
                "created": counts["created"],
                "edited": counts["edited"],
                "withdrawn": counts["withdrawn"],
                "teams": len(counts["teams"]),
                "withdrawal_rate": _percentage(counts["withdrawn"], counts["created"]),
            }
        )
    by_association.sort(
        key=lambda entry: (
            entry["name"],
            entry["abbr"],
            entry["association_id"],
        )
    )
    return {
        "events": {
            "created": created,
            "edited": edited,
            "withdrawn": withdrawn,
            "blocked": blocked,
            "distinct_teams": len(distinct_teams),
            "distinct_submitters": len(distinct_submitters),
        },
        "withdrawal_rate": _percentage(withdrawn, created),
        "adoption": {
            "teams_adopted": len(adopted_teams),
            "eligible_teams": eligible_teams,
            "adoption_rate": _percentage(len(adopted_teams), eligible_teams),
        },
        "name_kinds": name_kinds,
        "variant_rate": _percentage(name_kinds[NAME_KIND_VARIANT], classified_names),
        "new_rate": _percentage(name_kinds[NAME_KIND_NEW], classified_names),
        "free_text": {
            "additional_teams_known": known_teams,
            "additional_teams_free_text": free_teams,
            "additional_referees_known": known_referees,
            "additional_referees_free_text": free_referees,
            "free_text_share": _percentage(free_total, free_total + known_total),
        },
        "lead_time": {
            "average_lead_days": (
                round(sum(lead_days) / len(lead_days), 1) if lead_days else 0.0
            ),
            "median_lead_days": _median(lead_days),
        },
        "by_association": by_association,
    }


def build_flagfun_registration_stats(days_list):
    now = timezone.now()
    eligible_teams = public_teams().count()
    cutoff = now - timedelta(days=max(days_list))
    events = list(
        FlagFunEvent.objects.filter(created_at__gte=cutoff).values_list(
            "action", "outcome", "metadata", "actor_user_id", "created_at"
        )
    )
    associations = {
        pk: {"abbr": abbr, "name": name}
        for pk, abbr, name in Association.objects.values_list("pk", "abbr", "name")
    }
    windows = {}
    for days in days_list:
        window_cutoff = now - timedelta(days=days)
        window_events = [event for event in events if event[4] >= window_cutoff]
        windows[str(days)] = _window_report(window_events, eligible_teams, associations)
    return {
        "eligible_teams": eligible_teams,
        "windows": windows,
    }


@extend_schema(responses=OpenApiTypes.OBJECT)
class FlagFunRegistrationStatsView(APIView):
    permission_classes = [CanPermission("analytics.read", legacy=IsAdminUser)]

    def permission_denied(self, request, message=None, code=None):
        raise PermissionDenied(PERMISSION_DENIED_DETAIL)

    def get(self, request):
        try:
            days_list = _parse_days(request.query_params.get("days"))
        except ValueError:
            return Response(
                {"days": [_("journey.stats.days_invalid")]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(build_flagfun_registration_stats(days_list))
