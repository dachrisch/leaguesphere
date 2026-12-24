"""Read-only club and team management metrics for the journey dashboard.

The figures are derived at read time from the club, team, club-history and
leave/rename tables. The response is aggregate-only, query-count flat and
ETag guarded so the dashboard can show adoption, data completeness and stuck
leave/rename requests without new tracking tables.
"""

import json
import statistics
from collections import defaultdict
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone
from django.utils.cache import get_conditional_response
from django.utils.translation import gettext as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from core.authz.drf import CanPermission
from core.etag import build_etag
from gamedays.models import Club, ClubHistoryEntry, Team, TeamLeaveRenameRequest
from journey.views import PERMISSION_DENIED_DETAIL

ALLOWED_WINDOWS = (7, 30, 90)
DEFAULT_WINDOW = 30
CONTACT_FIELDS = ("homepage", "email", "facebook", "instagram", "youtube")
ADDRESS_FIELDS = ("street", "postal_code", "city", "country")
VENUE_FIELDS = (
    "venue_name",
    "venue_street",
    "venue_postal_code",
    "venue_city",
    "venue_country",
)


def _percentage(numerator, denominator):
    if not denominator:
        return 0.0
    return round(numerator / denominator * 100, 1)


def _parse_days(raw):
    if raw is None or raw == "":
        return [DEFAULT_WINDOW]
    try:
        parsed = [int(part.strip()) for part in str(raw).split(",") if part.strip()]
    except (TypeError, ValueError):
        raise ValueError("days") from None
    if not parsed or any(day not in ALLOWED_WINDOWS for day in parsed):
        raise ValueError("days")
    return list(dict.fromkeys(parsed))


def _filled(row, fields):
    return any(str(row.get(field) or "").strip() for field in fields)


def _snapshot(clubs, teams, sg_pairs):
    team_rows = list(teams)
    club_teams = defaultdict(set)
    for team in team_rows:
        if team["club_id"]:
            club_teams[team["club_id"]].add(team["id"])
    for team_id, club_id in sg_pairs:
        club_teams[club_id].add(team_id)

    club_stats = {
        "total": len(clubs),
        "with_teams": len(club_teams),
        "with_logo": 0,
        "with_contact": 0,
        "with_address": 0,
        "with_venue_address": 0,
        "with_coordinates": 0,
        "missing_venue": 0,
        "missing_coordinates": 0,
    }
    for club in clubs:
        has_venue = _filled(club, VENUE_FIELDS)
        has_coordinates = (
            club["venue_latitude"] is not None and club["venue_longitude"] is not None
        )
        club_stats["with_logo"] += int(bool(club["logo"]))
        club_stats["with_contact"] += int(_filled(club, CONTACT_FIELDS))
        club_stats["with_address"] += int(_filled(club, ADDRESS_FIELDS))
        club_stats["with_venue_address"] += int(has_venue)
        club_stats["with_coordinates"] += int(has_coordinates)
        club_stats["missing_venue"] += int(not has_venue)
        club_stats["missing_coordinates"] += int(has_venue and not has_coordinates)

    single_club_teams = sum(
        1 for team in team_rows if not team["is_sg"] and team["club_id"]
    )
    team_stats = {
        "total": len(team_rows),
        "with_club": single_club_teams,
        "sg": sum(1 for team in team_rows if team["is_sg"]),
        "without_single_club": sum(1 for team in team_rows if team["is_sg"]),
        "with_category": sum(1 for team in team_rows if team["category"]),
        "single_team_clubs": sum(
            1 for team_ids in club_teams.values() if len(team_ids) == 1
        ),
    }
    return club_stats, team_stats


def _empty_activity():
    return {
        "profile_updates": 0,
        "team_created": 0,
        "team_renamed": 0,
        "team_moved": 0,
        "referee_reassignments": 0,
        "sg_membership_changes": 0,
    }


def _empty_leave_rename():
    return {
        "submitted": 0,
        "pending": 0,
        "approved": 0,
        "rejected": 0,
        "decided": 0,
        "approval_rate": 0.0,
        "median_decision_hours": None,
        "with_new_club": 0,
        "club_changes": 0,
        "renames": 0,
    }


def _changes_club(row):
    if row["new_club_data"]:
        return True
    destination = row["destination_club_id"]
    return destination is not None and destination != row["source_club_id"]


def _is_rename(row):
    return bool(row["new_name"] or row["new_description"] or row["new_display_name"])


def _activity(history, cutoff):
    activity = _empty_activity()
    for row in history:
        if row["created_at"] < cutoff:
            continue
        action = row["action"]
        if action == "updated":
            activity["profile_updates"] += 1
        elif action == "team_added" and not (row["note"] or "").strip():
            activity["team_created"] += 1
        elif action == "team_removed":
            activity["team_moved"] += 1
        elif action == "renamed":
            activity["team_renamed"] += 1
        elif action == "referee_reassigned":
            activity["referee_reassignments"] += 1
        elif action in ("sg_member_added", "sg_member_removed"):
            activity["sg_membership_changes"] += 1
    return activity


def _median_hours(latencies):
    if not latencies:
        return None
    return round(statistics.median(latencies), 1)


def _leave_rename(requests, cutoff):
    selected = [row for row in requests if row["requested_at"] >= cutoff]
    result = _empty_leave_rename()
    result["submitted"] = len(selected)
    result["pending"] = sum(1 for row in selected if row["status"] == "pending")
    result["approved"] = sum(1 for row in selected if row["status"] == "approved")
    result["rejected"] = sum(1 for row in selected if row["status"] == "rejected")
    result["decided"] = result["approved"] + result["rejected"]
    result["approval_rate"] = _percentage(result["approved"], result["decided"])
    latencies = [
        (row["decided_at"] - row["requested_at"]).total_seconds() / 3600
        for row in selected
        if row["status"] in ("approved", "rejected") and row["decided_at"] is not None
    ]
    result["median_decision_hours"] = _median_hours(latencies)
    result["with_new_club"] = sum(1 for row in selected if row["new_club_data"])
    result["club_changes"] = sum(1 for row in selected if _changes_club(row))
    result["renames"] = sum(1 for row in selected if _is_rename(row))
    return result


def _pending_backlog(requests, now):
    pending = [row for row in requests if row["status"] == "pending"]
    if not pending:
        return {
            "total": 0,
            "older_than_7_days": 0,
            "older_than_30_days": 0,
            "oldest_days": None,
        }
    seven = now - timedelta(days=7)
    thirty = now - timedelta(days=30)
    ages = [(now - row["requested_at"]).total_seconds() / 86400 for row in pending]
    return {
        "total": len(pending),
        "older_than_7_days": sum(1 for row in pending if row["requested_at"] <= seven),
        "older_than_30_days": sum(
            1 for row in pending if row["requested_at"] <= thirty
        ),
        "oldest_days": round(max(ages), 1),
    }


def build_club_management_stats(days_list):
    """Build the club/team management analytics payload (5 fixed queries)."""
    now = timezone.now()
    max_days = max(days_list)
    fetch_cutoff = now - timedelta(days=max_days)

    clubs = list(
        Club.objects.values(
            "id",
            "logo",
            *CONTACT_FIELDS,
            *ADDRESS_FIELDS,
            *VENUE_FIELDS,
            "venue_latitude",
            "venue_longitude",
        )
    )
    teams = list(Team.objects.values("id", "club_id", "is_sg", "category"))
    sg_pairs = list(Team.sg_clubs.through.objects.values_list("team_id", "club_id"))
    history = list(
        ClubHistoryEntry.objects.filter(created_at__gte=fetch_cutoff).values(
            "action", "note", "created_at"
        )
    )
    requests = list(
        TeamLeaveRenameRequest.objects.filter(
            Q(requested_at__gte=fetch_cutoff) | Q(status="pending")
        ).values(
            "status",
            "requested_at",
            "decided_at",
            "new_club_data",
            "new_name",
            "new_description",
            "new_display_name",
            "source_club_id",
            "destination_club_id",
        )
    )

    club_stats, team_stats = _snapshot(clubs, teams, sg_pairs)
    windows = {}
    for days in days_list:
        cutoff = now - timedelta(days=days)
        windows[str(days)] = {
            "activity": _activity(history, cutoff),
            "leave_rename": _leave_rename(requests, cutoff),
        }
    return {
        "clubs": club_stats,
        "teams": team_stats,
        "windows": windows,
        "pending_backlog": _pending_backlog(requests, now),
    }


@extend_schema(responses=OpenApiTypes.OBJECT)
class ClubManagementStatsView(APIView):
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
        payload = build_club_management_stats(days_list)
        etag = build_etag(json.dumps(payload, sort_keys=True, separators=(",", ":")))
        headers = {"ETag": etag}
        conditional = get_conditional_response(request, etag=etag)
        if conditional is not None:
            conditional["ETag"] = etag
            return conditional
        return Response(payload, headers=headers)
