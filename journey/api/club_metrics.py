"""Read-only club metrics for the game-progress dashboard (#3244).

All values are computed at read time from the existing club, team, gameday,
result, roster and officials tables; no new event data or schema is added.
The response is query-count flat, drafts stay hidden through ``hide_drafts``
and only aggregate counts are exposed (no player names, pass numbers or
private data).
"""

import json
from collections import defaultdict
from datetime import timedelta

from django.utils import timezone
from django.utils.cache import get_conditional_response
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.authz.drf import CanPermission
from core.etag import build_etag
from gamedays.models import (
    Club,
    Gameinfo,
    Gameday,
    GameOfficial,
    Season,
)
from gamedays.service.fan_display import club_brand
from gamedays.service.club_metrics import (
    ADULTS,
    UNKNOWN,
    WOMEN,
    YOUTH,
    category_bucket,
    club_team_queryset,
    season_aggregates,
    select_club,
    venue_gameday_q,
)
from gamedays.service.club_visibility import public_clubs
from gamedays.service.draft_visibility import hide_drafts
from officials.models import CrewPosition
from officials.service.club_referees import club_referee_count
from officials.service.crew_positions import merge_crew_positions
from officials.service.officials_compliance_service import (
    compute_gameday_officials_compliance,
)
from roster.service.club_roster_metrics import (
    category_roster_counts,
    team_seasons,
)
from .club_metrics_serializers import ClubMetricsResponseSerializer

WINDOW_PAST_DAYS = 7
WINDOW_FUTURE_DAYS = 14
LIVE_STATUSES = (Gameinfo.STATUS_IN_PROGRESS, "1. Halbzeit", "2. Halbzeit")


def _window(today=None):
    today = today or timezone.now().date()
    return (
        today - timedelta(days=WINDOW_PAST_DAYS),
        today + timedelta(days=WINDOW_FUTURE_DAYS),
    )


def _find_club(clubs, raw):
    """Compatibility wrapper over the shared resolver used by both endpoints."""
    return select_club(clubs, raw)


def _category_row(key, teams_per_bucket, counts):
    players, sideline = counts.get(key, (0, 0))
    return {
        "key": key,
        "teams": teams_per_bucket.get(key, 0),
        "players": players,
        "sideline": sideline,
    }


def _category_rows(teams_per_bucket, counts):
    rows = [
        _category_row(ADULTS, teams_per_bucket, counts),
        _category_row(WOMEN, teams_per_bucket, counts),
        _category_row(YOUTH, teams_per_bucket, counts),
    ]
    unknown = _category_row(UNKNOWN, teams_per_bucket, counts)
    if unknown["teams"] or unknown["players"] or unknown["sideline"]:
        rows.append(unknown)
    return rows


def _upcoming_gamedays(club, start, end):
    query = venue_gameday_q(club)
    if query is None:
        return []
    gamedays = (
        Gameday.objects.filter(query, date__gte=start, date__lte=end)
        .select_related("league", "season")
        .order_by("date", "start", "pk")
    )
    gamedays = hide_drafts(gamedays, None, legacy_public=True)
    return [
        {
            "id": gameday.pk,
            "name": gameday.name,
            "date": gameday.date.isoformat(),
            "start": gameday.start.isoformat(),
            "league": gameday.league_id,
            "league_display": gameday.league.name,
            "season": gameday.season_id,
            "season_display": gameday.season.name,
        }
        for gameday in gamedays
    ]


def _in_window_games(team_ids, start, end):
    if not team_ids:
        return []
    games = Gameinfo.objects.filter(
        gameresult__team_id__in=team_ids,
        gameday__date__gte=start,
        gameday__date__lte=end,
    )
    games = hide_drafts(games, None, "gameday__", legacy_public=True)
    return list(
        games.values(
            "id",
            "status",
            "gameday_id",
            "gameday__league_id",
            "gameday__date",
        ).distinct()
    )


def _required_positions_by_league(league_ids):
    configured = defaultdict(list)
    for row in (
        CrewPosition.objects.filter(league_id__in=league_ids)
        .order_by("league_id", "order", "id")
        .values("league_id", "position", "label", "order", "required")
    ):
        configured[row["league_id"]].append(row)
    return {
        league_id: [
            slot["position"]
            for slot in merge_crew_positions(configured.get(league_id, []))
            if slot["required"]
        ]
        for league_id in league_ids
    }


def _referee_coverage(games):
    empty = {
        "games": 0,
        "required_positions": 0,
        "assigned_positions": 0,
        "fully_covered_games": 0,
        "coverage_rate": 0.0,
        "license_checked_games": 0,
        "license_compliant_games": 0,
    }
    if not games:
        return empty

    game_ids = [game["id"] for game in games]
    gameday_ids = sorted({game["gameday_id"] for game in games})
    league_ids = sorted({game["gameday__league_id"] for game in games})
    required_by_league = _required_positions_by_league(league_ids)

    assigned_by_game = defaultdict(set)
    for row in GameOfficial.objects.filter(
        gameinfo_id__in=game_ids, official_id__isnull=False
    ).values("gameinfo_id", "position"):
        assigned_by_game[row["gameinfo_id"]].add(row["position"])

    required_total = 0
    assigned_total = 0
    fully_covered = 0
    for game in games:
        required = set(required_by_league.get(game["gameday__league_id"], ()))
        assigned = assigned_by_game.get(game["id"], set())
        required_total += len(required)
        assigned_total += len(required & assigned)
        if required <= assigned:
            fully_covered += 1

    compliance = compute_gameday_officials_compliance(gameday_ids)
    license_checked = 0
    license_compliant = 0
    for game in games:
        gameday_status = compliance.get(game["gameday_id"])
        if gameday_status is None or not gameday_status.is_checked:
            continue
        license_checked += 1
        if not gameday_status.game_violations.get(game["id"]):
            license_compliant += 1

    return {
        "games": len(games),
        "required_positions": required_total,
        "assigned_positions": assigned_total,
        "fully_covered_games": fully_covered,
        "coverage_rate": (
            round(assigned_total / required_total * 100, 1) if required_total else 0.0
        ),
        "license_checked_games": license_checked,
        "license_compliant_games": license_compliant,
    }


def _season_payload(club, teams):
    team_ids = [team.pk for team in teams]
    _season_by_team, club_season_id = team_seasons(team_ids)
    club_season = (
        Season.objects.filter(pk=club_season_id).first() if club_season_id else None
    )
    counts = category_roster_counts(team_ids, club_season)
    teams_per_bucket = {}
    for team in teams:
        key = category_bucket(team.category)
        teams_per_bucket[key] = teams_per_bucket.get(key, 0) + 1
    stats = season_aggregates(
        team_ids,
        club_season,
        legacy_public=True,
        hide_draft_gamedays=True,
    )
    return {
        "season": (
            {"id": club_season.pk, "name": club_season.name}
            if club_season is not None
            else None
        ),
        "season_aggregates": {
            "categories": _category_rows(teams_per_bucket, counts),
            "referees": club_referee_count(club),
            **stats,
        },
    }


def build_club_payload(club, today=None):
    """The selected club's in-window and season metrics."""
    today = today or timezone.now().date()
    start, end = _window(today)
    teams = list(club_team_queryset(club))
    team_ids = [team.pk for team in teams]
    season_payload = _season_payload(club, teams)
    upcoming = _upcoming_gamedays(club, today, end)
    games = _in_window_games(team_ids, start, end)
    live_games = sum(1 for game in games if game["status"] in LIVE_STATUSES)
    recent_results = sum(
        1
        for game in games
        if game["status"] == Gameinfo.STATUS_COMPLETED
        and game["gameday__date"] <= today
    )
    return {
        "id": club.pk,
        "name": club.name,
        "display_name": club_brand(club),
        "slug": club.slug,
        **season_payload,
        "in_window": {
            "upcoming_gamedays": upcoming,
            "live_games": live_games,
            "recent_results": recent_results,
            "referee_coverage": _referee_coverage(games),
        },
    }


@extend_schema(
    parameters=[
        OpenApiParameter(
            "club",
            OpenApiTypes.STR,
            OpenApiParameter.QUERY,
            description="Club id or slug.",
        ),
    ],
    responses=ClubMetricsResponseSerializer,
)
class ClubMetricsView(APIView):
    """Read-only club selector list plus the selected club's metrics."""

    permission_classes = [CanPermission("analytics.read", legacy=IsAuthenticated)]

    def get(self, request):
        clubs = list(public_clubs(Club.objects.order_by("name")))
        raw_club = request.query_params.get("club")
        selected = None
        if raw_club not in (None, ""):
            selected = select_club(clubs, raw_club)
            if selected is None:
                raise NotFound()

        start, end = _window()
        payload = {
            "window": {"start": start.isoformat(), "end": end.isoformat()},
            "clubs": [
                {
                    "id": club.pk,
                    "name": club.name,
                    "display_name": club_brand(club),
                    "slug": club.slug,
                }
                for club in clubs
            ],
            "club": (build_club_payload(selected) if selected is not None else None),
        }
        etag = build_etag(
            "journey-club-metrics",
            request.GET.urlencode() or "all",
            json.dumps(payload, sort_keys=True, separators=(",", ":")),
        )
        headers = {"ETag": etag}
        conditional = get_conditional_response(request, etag=etag)
        if conditional is not None:
            conditional["ETag"] = etag
            return conditional
        return Response(payload, headers=headers)
