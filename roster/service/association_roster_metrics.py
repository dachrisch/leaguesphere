"""Roster aggregates for an association dashboard."""

from django.db.models import Count, Q

from gamedays.models import Team
from gamedays.service.club_metrics import category_bucket
from roster.models import Playerlist
from roster.service.roster_season_service import RosterSeasonService


def _association_teams(association):
    return Team.objects.filter(
        Q(club__association=association) | Q(association=association)
    )


def association_category_counts(association, season=None):
    """``bucket -> {teams, players, sideline}`` for member and rep teams."""
    teams = list(_association_teams(association).only("pk", "category"))
    result = {}
    for team in teams:
        bucket = category_bucket(team.category)
        row = result.setdefault(bucket, {"teams": 0, "players": 0, "sideline": 0})
        row["teams"] += 1
    if season is None:
        return result
    rows = (
        Playerlist.objects.filter(team__in=teams)
        .filter(RosterSeasonService.season_scope(season))
        .values("team__category")
        .annotate(
            players=Count("id", filter=Q(sideline_role__isnull=True)),
            sideline=Count("id", filter=Q(sideline_role__isnull=False)),
        )
    )
    for row in rows:
        bucket = category_bucket(row["team__category"])
        entry = result.setdefault(bucket, {"teams": 0, "players": 0, "sideline": 0})
        entry["players"] += row["players"]
        entry["sideline"] += row["sideline"]
    return result
