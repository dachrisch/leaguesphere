"""Read-only roster management aggregation over roster tables and history.

The roster app never emits journey events for these workflows. This module
derives adoption, workflow and readiness metrics at read time from the tables
that already exist. It exposes only aggregate counts and internal ids; player
notes, names and pass numbers never enter the response.

Page opens (`roster_opened`) are an accepted v1 omission: these metrics come
from stored rows, not from UI events, so there is no honest "opens" figure to
report. A follow-up can add one once the roster UI tracks opens.
"""

import json
import statistics
from datetime import timedelta

from django.db.models import Count, Q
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
from gamedays.models import Gameresult, Season, SeasonLeagueTeam
from journey.views import PERMISSION_DENIED_DETAIL
from passcheck.models import PasscheckVerification
from roster.models import (
    PassNumberChangeRequest,
    PlayerBan,
    PlayerHistoryEntry,
    Playerlist,
    PlayerlistGameday,
    PlayerlistTransfer,
    SidelinePresence,
)

ALLOWED_WINDOWS = (7, 30, 90)
DEFAULT_WINDOW = 30
FETCH_WINDOW_DAYS = 90
ROSTER_CHANGE_ACTIONS = {"created", "updated", "left", "reactivated"}
YEAR_SLUG_LENGTH = 4
MAX_NUMERIC_PK_DIGITS = 18
REQUEST_KINDS = ("pass_number", "jersey_number", "markers")


def _percentage(numerator, denominator):
    if not denominator:
        return 0.0
    return round(numerator / denominator * 100, 1)


def _numeric_pk(raw):
    """Return the integer a filter value denotes, or None.

    ``isdecimal`` rejects superscript digits (``'²'``) that ``int`` cannot
    parse, and the length cap keeps ``int`` clear of its string-digit limit,
    so a hostile query value can never raise ``ValueError`` here.
    """
    text = str(raw).strip()
    if not text.isdecimal() or len(text) > MAX_NUMERIC_PK_DIGITS:
        return None
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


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


def _resolve_season(raw, today=None):
    today = today or timezone.localdate()
    requested = str(today.year) if raw in (None, "") else str(raw).strip()
    condition = Q(name=requested) | Q(name__icontains=requested)
    numeric_pk = _numeric_pk(requested)
    if numeric_pk is not None:
        condition |= Q(pk=numeric_pk)
    matches = list(Season.objects.filter(condition).order_by("pk"))
    for season in matches:
        if season.name == requested:
            return season
    if numeric_pk is not None:
        for season in matches:
            if season.pk == numeric_pk:
                return season
    contains = [
        season for season in matches if requested.lower() in season.name.lower()
    ]
    return contains[0] if contains else None


def _league_matches(league_id, league_name, raw):
    if raw in (None, ""):
        return True
    requested = str(raw).strip()
    numeric_pk = _numeric_pk(requested)
    if numeric_pk is not None:
        return league_id == numeric_pk
    return league_name.lower() == requested.lower()


def _season_roster_condition(season):
    condition = Q(season=season) | Q(
        pk__in=PlayerlistGameday.objects.filter(gameday__season=season).values(
            "playerlist_id"
        )
    )
    slug = season.slug
    if slug and len(slug) == YEAR_SLUG_LENGTH and slug.isdigit():
        condition |= Q(season__isnull=True, joined_on__year=int(slug))
    return condition


def _empty_transfer():
    return {
        "pending": 0,
        "approved": 0,
        "rejected": 0,
        "decided": 0,
        "approval_rate": 0.0,
        "median_decision_hours": None,
    }


def _request_kind_empty():
    return {
        "submitted": 0,
        "pending": 0,
        "approved": 0,
        "rejected": 0,
        "decided": 0,
        "approval_rate": 0.0,
        "median_decision_hours": None,
    }


def _empty_request():
    return {
        "submitted": 0,
        "pending": 0,
        "approved": 0,
        "rejected": 0,
        "decided": 0,
        "approval_rate": 0.0,
        "median_decision_hours": None,
        "by_kind": {kind: _request_kind_empty() for kind in REQUEST_KINDS},
    }


def _empty_adoption():
    return {
        "active_teams": 0,
        "roster_changes": 0,
        "transfers_decided": 0,
        "transfer_approval_rate": 0.0,
        "requests_decided": 0,
        "request_approval_rate": 0.0,
        "bans_recorded": 0,
        "season_carryovers": 0,
        "imports": 0,
    }


def _empty_bans():
    return {"created": 0, "active": 0, "lifted": 0, "transfer_bans": 0}


def _empty_sideline():
    return {
        "selected_presences": 0,
        "gamedays_with_sideline": 0,
        "gamedays_with_passcheck": 0,
        "gameday_rate": 0.0,
    }


def _empty_readiness():
    return {
        "registered_teams": 0,
        "teams_with_active_players": 0,
        "active_player_rows": 0,
        "sideline_entries": 0,
        "teams_with_sideline_entries": 0,
        "participating_teams": 0,
        "teams_with_gameday_selection": 0,
        "player_coverage_rate": 0.0,
        "gameday_selection_rate": 0.0,
    }


def _empty_window():
    return {
        "adoption": _empty_adoption(),
        "transfers": _empty_transfer(),
        "requests": _empty_request(),
        "bans": _empty_bans(),
        "sideline": _empty_sideline(),
        "by_league": [],
    }


def _empty_payload(season, days_list):
    return {
        "season": season.name if season is not None else None,
        "windows": {str(days): _empty_window() for days in days_list},
        "readiness": _empty_readiness(),
    }


def _median_hours(latencies):
    if not latencies:
        return None
    return round(statistics.median(latencies), 1)


def _hours_between(start, end):
    return (end - start).total_seconds() / 3600


def _funnel(rows, cutoff, decided_key, *, include_submitted):
    selected = [row for row in rows if row["created_at"] >= cutoff]
    pending = sum(1 for row in selected if row["status"] == "pending")
    approved = sum(1 for row in selected if row["status"] == "approved")
    rejected = sum(1 for row in selected if row["status"] == "rejected")
    latencies = [
        _hours_between(row["created_at"], row[decided_key])
        for row in selected
        if row["status"] in ("approved", "rejected") and row[decided_key] is not None
    ]
    decided = approved + rejected
    result = {
        "pending": pending,
        "approved": approved,
        "rejected": rejected,
        "decided": decided,
        "approval_rate": _percentage(approved, decided),
        "median_decision_hours": _median_hours(latencies),
    }
    if include_submitted:
        result = {"submitted": len(selected), **result}
    return result, selected


def _request_matches_kind(row, kind):
    if kind == "pass_number":
        return bool(row["requested_number"])
    if kind == "jersey_number":
        return row["requested_jersey_number"] is not None
    return (
        row["requested_foreigner_marker"] is not None
        or row["requested_has_youth_pass"] is not None
    )


def _request_status(rows, cutoff):
    result, selected = _funnel(rows, cutoff, "decided_at", include_submitted=True)
    result["by_kind"] = {}
    for kind in REQUEST_KINDS:
        kind_rows = [row for row in rows if _request_matches_kind(row, kind)]
        result["by_kind"][kind], _ = _funnel(
            kind_rows, cutoff, "decided_at", include_submitted=True
        )
    return result, selected


def _ban_metrics(rows, cutoff):
    created = [row for row in rows if row["created_at"] >= cutoff]
    active = [row for row in created if row["lifted_at"] is None]
    lifted = [
        row
        for row in rows
        if row["lifted_at"] is not None and row["lifted_at"] >= cutoff
    ]
    transfer_bans = [
        row
        for row in created
        if row["ban_type"] == "transfer" and row["transfer__status"] == "approved"
    ]
    return {
        "created": len(created),
        "active": len(active),
        "lifted": len(lifted),
        "transfer_bans": len(transfer_bans),
    }, created


def _distinct_runs(rows, action, cutoff, localize):
    runs = {
        (
            row["playerlist__team_id"],
            row["playerlist__season_id"],
            localize(row["created_at"]).date(),
        )
        for row in rows
        if row["action"] == action and row["created_at"] >= cutoff
    }
    return len(runs)


def _window_metrics(
    *,
    history,
    transfers,
    requests,
    bans,
    sideline,
    passchecks,
    now,
    today,
    days,
):
    cutoff = now - timedelta(days=days)
    date_cutoff = today - timedelta(days=days)

    transfer_metrics, selected_transfers = _funnel(
        transfers, cutoff, "approval_date", include_submitted=False
    )
    request_metrics, selected_requests = _request_status(requests, cutoff)
    ban_metrics, selected_bans = _ban_metrics(bans, cutoff)

    active_teams = {
        row["playerlist__team_id"]
        for row in history
        if row["created_at"] >= cutoff and row["playerlist__team_id"] is not None
    }
    for row in selected_transfers:
        active_teams.add(row["current_team__team_id"])
        active_teams.add(row["new_team_id"])
    for row in selected_requests:
        active_teams.add(row["playerlist__team_id"])
    for row in selected_bans:
        active_teams.update(row["_team_ids"])
    active_teams.discard(None)

    roster_changes = sum(
        1
        for row in history
        if row["created_at"] >= cutoff and row["action"] in ROSTER_CHANGE_ACTIONS
    )
    localize = timezone.localtime
    carryovers = _distinct_runs(history, "season_carried_over", cutoff, localize)
    imports = _distinct_runs(history, "imported", cutoff, localize)

    selected_history_window = [row for row in history if row["created_at"] >= cutoff]
    for row in selected_history_window:
        if (
            row["playerlist__team_id"] is not None
            and row["action"] in ROSTER_CHANGE_ACTIONS
        ):
            active_teams.add(row["playerlist__team_id"])

    selected_sideline = [
        row for row in sideline if date_cutoff <= row["gameday__date"] <= today
    ]
    selected_passchecks = [
        row for row in passchecks if date_cutoff <= row["gameday__date"] <= today
    ]
    sideline_gamedays = {row["gameday_id"] for row in selected_sideline}
    passcheck_gamedays = {row["gameday_id"] for row in selected_passchecks}

    adoption = {
        "active_teams": len(active_teams),
        "roster_changes": roster_changes,
        "transfers_decided": transfer_metrics["decided"],
        "transfer_approval_rate": transfer_metrics["approval_rate"],
        "requests_decided": request_metrics["decided"],
        "request_approval_rate": request_metrics["approval_rate"],
        "bans_recorded": ban_metrics["created"],
        "season_carryovers": carryovers,
        "imports": imports,
    }
    sideline_metrics = {
        "selected_presences": len(selected_sideline),
        "gamedays_with_sideline": len(sideline_gamedays),
        "gamedays_with_passcheck": len(passcheck_gamedays),
        "gameday_rate": _percentage(len(sideline_gamedays), len(passcheck_gamedays)),
    }
    return {
        "adoption": adoption,
        "transfers": transfer_metrics,
        "requests": request_metrics,
        "bans": ban_metrics,
        "sideline": sideline_metrics,
    }


def _ban_team_rows(rows, player_teams, allowed_teams):
    result = []
    for row in rows:
        teams = set(player_teams.get(row["player_id"], set()))
        if allowed_teams is not None:
            teams &= allowed_teams
            if not teams:
                continue
        item = dict(row)
        item["_team_ids"] = teams
        result.append(item)
    return result


def _subset_for_teams(
    *,
    history,
    transfers,
    requests,
    bans,
    sideline,
    passchecks,
    player_teams,
    teams,
    allowed_teams,
):
    return {
        "history": [row for row in history if row["playerlist__team_id"] in teams],
        "transfers": [
            row
            for row in transfers
            if row["current_team__team_id"] in teams or row["new_team_id"] in teams
        ],
        "requests": [row for row in requests if row["playerlist__team_id"] in teams],
        "bans": _ban_team_rows(bans, player_teams, allowed_teams),
        "sideline": [row for row in sideline if row["playerlist__team_id"] in teams],
        "passchecks": [row for row in passchecks if row["team_id"] in teams],
    }


def build_roster_management_stats(days_list, league_filter=None, season_filter=None):
    """Build the roster management analytics payload (12 fixed queries)."""
    today = timezone.localdate()
    season = _resolve_season(season_filter, today)
    if season is None:
        return _empty_payload(None, days_list)

    now = timezone.now()
    fetch_cutoff = now - timedelta(days=FETCH_WINDOW_DAYS)
    fetch_date_cutoff = today - timedelta(days=FETCH_WINDOW_DAYS)

    registrations = list(
        SeasonLeagueTeam.objects.filter(season=season)
        .values_list("league_id", "league__name", "teams__id")
        .order_by("league_id", "league__name")
    )
    league_entries = {}
    for league_id, league_name, team_id in registrations:
        if not _league_matches(league_id, league_name, league_filter):
            continue
        entry = league_entries.setdefault(
            league_id,
            {"league_id": league_id, "league_name": league_name, "team_ids": set()},
        )
        if team_id is not None:
            entry["team_ids"].add(team_id)

    league_filtered = league_filter not in (None, "")
    registered_team_ids = {
        team_id for entry in league_entries.values() for team_id in entry["team_ids"]
    }
    scoped_rows = Playerlist.objects.filter(_season_roster_condition(season))
    if league_filtered:
        scoped_rows = scoped_rows.filter(team_id__in=registered_team_ids)

    row_stats = scoped_rows.aggregate(
        total=Count("id"),
        active_players=Count(
            "id",
            filter=Q(
                left_on__isnull=True,
                sideline_role__isnull=True,
                team_id__in=registered_team_ids,
            ),
        ),
        active_sideline=Count(
            "id",
            filter=Q(
                left_on__isnull=True,
                sideline_role__isnull=False,
                team_id__in=registered_team_ids,
            ),
        ),
        teams_with_players=Count(
            "team_id",
            distinct=True,
            filter=Q(
                left_on__isnull=True,
                sideline_role__isnull=True,
                team_id__in=registered_team_ids,
            ),
        ),
        teams_with_sideline=Count(
            "team_id",
            distinct=True,
            filter=Q(
                left_on__isnull=True,
                sideline_role__isnull=False,
                team_id__in=registered_team_ids,
            ),
        ),
    )

    player_teams = {}
    for team_id, player_id in scoped_rows.values_list("team_id", "player_id"):
        player_teams.setdefault(player_id, set()).add(team_id)

    participating_qs = Gameresult.objects.filter(
        gameinfo__gameday__season=season
    ).exclude(team__isnull=True)
    if league_filtered:
        participating_qs = participating_qs.filter(team_id__in=registered_team_ids)
    participating_teams = set(
        participating_qs.values_list("team_id", flat=True).distinct()
    )

    selected_team_ids = set(
        PlayerlistGameday.objects.filter(
            gameday__season=season, playerlist__in=scoped_rows
        )
        .values_list("playerlist__team_id", flat=True)
        .distinct()
    )
    selected_participants = participating_teams & selected_team_ids
    readiness = {
        "registered_teams": len(registered_team_ids),
        "teams_with_active_players": row_stats["teams_with_players"] or 0,
        "active_player_rows": row_stats["active_players"] or 0,
        "sideline_entries": row_stats["active_sideline"] or 0,
        "teams_with_sideline_entries": row_stats["teams_with_sideline"] or 0,
        "participating_teams": len(participating_teams),
        "teams_with_gameday_selection": len(selected_participants),
        "player_coverage_rate": _percentage(
            row_stats["teams_with_players"] or 0, len(registered_team_ids)
        ),
        "gameday_selection_rate": _percentage(
            len(selected_participants), len(participating_teams)
        ),
    }

    history = list(
        PlayerHistoryEntry.objects.filter(
            created_at__gte=fetch_cutoff, playerlist__in=scoped_rows
        ).values(
            "action",
            "created_at",
            "playerlist__team_id",
            "playerlist__season_id",
        )
    )

    transfers_qs = PlayerlistTransfer.objects.filter(
        Q(season=season) | Q(season__isnull=True, current_team__in=scoped_rows),
        created_at__gte=fetch_cutoff,
    )
    if league_filtered:
        transfers_qs = transfers_qs.filter(
            Q(current_team__team_id__in=registered_team_ids)
            | Q(new_team_id__in=registered_team_ids)
        )
    transfers = list(
        transfers_qs.values(
            "status",
            "created_at",
            "approval_date",
            "current_team__team_id",
            "new_team_id",
        )
    )

    requests = list(
        PassNumberChangeRequest.objects.filter(
            created_at__gte=fetch_cutoff, playerlist__in=scoped_rows
        ).values(
            "status",
            "created_at",
            "decided_at",
            "requested_number",
            "requested_jersey_number",
            "requested_foreigner_marker",
            "requested_has_youth_pass",
            "playerlist__team_id",
        )
    )

    ban_rows = list(
        PlayerBan.objects.filter(
            Q(created_at__gte=fetch_cutoff) | Q(lifted_at__gte=fetch_cutoff),
            player_id__in=scoped_rows.values("player_id"),
        ).values(
            "player_id",
            "created_at",
            "lifted_at",
            "ban_type",
            "transfer__status",
        )
    )
    bans = _ban_team_rows(
        ban_rows, player_teams, registered_team_ids if league_filtered else None
    )

    sideline = list(
        SidelinePresence.objects.filter(
            present=True,
            gameday__season=season,
            gameday__date__gte=fetch_date_cutoff,
            gameday__date__lte=today,
            playerlist__in=scoped_rows,
        ).values("gameday_id", "playerlist__team_id", "gameday__date")
    )

    passcheck_qs = PasscheckVerification.objects.filter(
        gameday__season=season,
        gameday__date__gte=fetch_date_cutoff,
        gameday__date__lte=today,
    )
    if league_filtered:
        passcheck_qs = passcheck_qs.filter(team_id__in=registered_team_ids)
    passchecks = list(passcheck_qs.values("gameday_id", "team_id", "gameday__date"))

    source = {
        "history": history,
        "transfers": transfers,
        "requests": requests,
        "bans": bans,
        "sideline": sideline,
        "passchecks": passchecks,
    }
    windows = {}
    for days in days_list:
        window = _window_metrics(
            **source,
            now=now,
            today=today,
            days=days,
        )
        by_league = []
        for league_id in sorted(
            league_entries, key=lambda pk: league_entries[pk]["league_name"]
        ):
            entry = league_entries[league_id]
            subset = _subset_for_teams(
                **source,
                player_teams=player_teams,
                teams=entry["team_ids"],
                allowed_teams=entry["team_ids"],
            )
            league_window = _window_metrics(
                **subset,
                now=now,
                today=today,
                days=days,
            )
            league_window["league_id"] = entry["league_id"]
            league_window["league_name"] = entry["league_name"]
            by_league.append(league_window)
        window["by_league"] = by_league
        windows[str(days)] = window

    return {
        "season": season.name,
        "windows": windows,
        "readiness": readiness,
    }


@extend_schema(responses=OpenApiTypes.OBJECT)
class RosterManagementStatsView(APIView):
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
        payload = build_roster_management_stats(
            days_list,
            league_filter=request.query_params.get("league"),
            season_filter=request.query_params.get("season"),
        )
        etag = build_etag(json.dumps(payload, sort_keys=True, separators=(",", ":")))
        headers = {"ETag": etag}
        conditional = get_conditional_response(request, etag=etag)
        if conditional is not None:
            conditional["ETag"] = etag
            return conditional
        return Response(payload, headers=headers)
