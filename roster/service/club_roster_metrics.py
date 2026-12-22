"""Club roster and season helpers shared by the club page and journey (#3244).

Both surfaces use the roster's own newest-season rule and season scope so the
numbers cannot drift from what the roster page lists.
"""

from typing import Dict, Optional, Tuple

from django.db.models import Count, Q

from gamedays.models import SeasonLeagueTeam
from gamedays.service.club_metrics import category_bucket
from roster.models import Playerlist
from roster.service.roster_season_service import RosterSeasonService


def team_seasons(team_ids) -> Tuple[Dict[int, int], Optional[int]]:
    """``(current season per team, newest season of the club)``, one query."""
    team_ids = list(team_ids)
    if not team_ids:
        return {}, None
    newest = RosterSeasonService.newest_seasons(
        SeasonLeagueTeam.objects.filter(teams__id__in=team_ids).values_list(
            "teams__id", "season_id", "season__slug"
        )
    )
    season_by_team = {
        team_id: season_id for team_id, (season_id, _slug) in newest.items()
    }
    club_season_id = (
        max(newest.values(), key=lambda item: item[1])[0] if newest else None
    )
    return season_by_team, club_season_id


def category_roster_counts(team_ids, season) -> Dict[str, Tuple[int, int]]:
    """``bucket -> (players, sideline)`` of the season's roster, one query."""
    team_ids = list(team_ids)
    counts: Dict[str, Tuple[int, int]] = {}
    if season is None or not team_ids:
        return counts
    rows = (
        Playerlist.objects.filter(team_id__in=team_ids)
        .filter(RosterSeasonService.season_scope(season))
        .values("team__category")
        .annotate(
            players=Count("id", filter=Q(sideline_role__isnull=True)),
            sideline=Count("id", filter=Q(sideline_role__isnull=False)),
        )
    )
    for row in rows:
        key = category_bucket(row["team__category"])
        players, sideline = counts.get(key, (0, 0))
        counts[key] = (players + row["players"], sideline + row["sideline"])
    return counts
