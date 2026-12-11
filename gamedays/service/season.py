"""The current season of a league and derived team membership (R1-4, D2, D10, D32).

``Season`` has no dates, so "current" is derived: the newest season (by
``slug``) that has a ``SeasonLeagueTeam`` row for the league. A team has no
league of its own: its league is where it plays in the newest season it
appears in. Seasons are ranked by ``slug``, as strings: this is right only while
season names share one format (``2024``, ``2025``); mixed formats would rank
wrongly. ``SeasonLeagueTeam`` is unique per ``(season, league)`` since R2-1.
"""

from typing import FrozenSet, Optional, Union

from django.db.models import Exists, OuterRef

from gamedays.models import Association, League, Season, SeasonLeagueTeam, Team


def _pk(obj: Union[int, League, Team, Season]) -> int:
    return obj if isinstance(obj, int) else obj.pk


def current_season(league: Union[int, League]) -> Optional[Season]:
    """The newest season with a ``SeasonLeagueTeam`` row for ``league`` (1 query)."""
    return (
        Season.objects.filter(seasonleagueteam__league_id=_pk(league))
        .order_by("-slug")
        .first()
    )


def teams_for(league: Union[int, League], season: Union[int, Season]):
    """Teams of ``league`` in ``season``: a queryset, one row per team.

    A rights check must also intersect with ``current_league_ids(team)``: a team
    that moved to another league is still listed here for the old league's own
    current season until that league registers the next one (D32).
    """
    return Team.objects.filter(
        seasonleagueteam__league_id=_pk(league),
        seasonleagueteam__season_id=_pk(season),
    ).distinct()


def current_league_ids(team: Union[int, Team]) -> FrozenSet[int]:
    """The leagues a team plays in, in the newest season it appears in (1 query).

    Rights over a team apply only there (D32). Empty when the team has no row.
    """
    rows = list(
        SeasonLeagueTeam.objects.filter(teams=_pk(team)).values_list(
            "season__slug", "league_id"
        )
    )
    if not rows:
        return frozenset()
    newest = max(slug for slug, _ in rows)
    return frozenset(league_id for slug, league_id in rows if slug == newest)


def association_league_ids(
    association: Optional[Union[int, Association]],
) -> FrozenSet[int]:
    """The leagues "in" an association (D39): leagues whose current season has a
    team of that association (1 query, whatever the number of leagues).

    "Current season" is exactly ``current_season(league)``: the newest season
    (by ``slug``) with a ``SeasonLeagueTeam`` row for the league. The query reads
    each ``(league, season)`` row once, with whether it holds a team of the
    association; the newest slug per league is picked here, as
    ``current_season`` picks it. Empty for no association.
    """
    if association is None:
        return frozenset()
    has_team = Exists(
        SeasonLeagueTeam.teams.through.objects.filter(
            seasonleagueteam_id=OuterRef("pk"),
            team__association_id=_pk(association),
        )
    )
    newest: dict = {}
    for league_id, slug, hit in SeasonLeagueTeam.objects.values_list(
        "league_id", "season__slug"
    ).annotate(hit=has_team):
        # the newest slug wins, whatever order the rows come in (one row per
        # season and league, so slugs never tie within a league)
        newest[league_id] = max(newest.get(league_id, (slug, hit)), (slug, hit))
    return frozenset(league_id for league_id, (_, hit) in newest.items() if hit)
