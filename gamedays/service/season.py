"""The current season of a league and derived team membership (R1-4, D2, D10, D32).

``Season`` has no dates, so "current" is derived: the newest season (by
``slug``) that has a ``SeasonLeagueTeam`` row for the league. A team has no
league of its own: its league is where it plays in the newest season it
appears in. Seasons are ranked by ``slug``, as strings: this is right only while
season names share one format (``2024``, ``2025``); mixed formats would rank
wrongly. ``SeasonLeagueTeam`` is unique per ``(season, league)`` since R2-1.
"""

from typing import Callable, Dict, FrozenSet, Optional, Sequence, Union

from django.db.models import Exists, OuterRef, Q, Subquery

from gamedays.models import Association, League, Season, SeasonLeagueTeam, Team

# D10's league override (R4-3) is injected from ``league_table``: that app is
# above this one, so the edge may not point down. The provider returns a ``Q``
# for ``Season`` (or ``None``), merged into the one query below.
_override_provider: Optional[Callable[[int], Optional[Q]]] = None


def register_season_override(provider: Optional[Callable[[int], Optional[Q]]]) -> None:
    """Install the league's current-season override provider (D10, R4-3)."""
    global _override_provider
    _override_provider = provider


def _override_query(league_id: int) -> Q:
    if _override_provider is None:
        return Q(pk__in=[])
    query = _override_provider(league_id)
    return Q(pk__in=[]) if query is None else query


def _pk(obj: Union[int, League, Team, Season]) -> int:
    return obj if isinstance(obj, int) else obj.pk


def current_season(league: Union[int, League]) -> Optional[Season]:
    """The current season of ``league`` (1 query).

    The newest season (by ``slug``) with a ``SeasonLeagueTeam`` row for the
    league. A stored concentration override (D10, ``LeagueSeasonConfig
    .current_for_league``, written forward only by R4-3) that names a newer
    season wins; one that names an older season never moves the answer back.
    """
    league_id = _pk(league)
    return (
        Season.objects.filter(
            Q(seasonleagueteam__league_id=league_id) | _override_query(league_id)
        )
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


def current_league_ids_by_team(
    team_ids: Sequence[int],
) -> Dict[int, FrozenSet[int]]:
    """``current_league_ids`` for many teams in one query (D32).

    Every requested team appears in the mapping, with an empty frozenset when
    it has no ``SeasonLeagueTeam`` row.
    """
    ids = list(dict.fromkeys(team_ids))
    if not ids:
        return {}
    rows_by_team: Dict[int, list] = {}
    for team_id, slug, league_id in SeasonLeagueTeam.objects.filter(
        teams__id__in=ids
    ).values_list("teams__pk", "season__slug", "league_id"):
        rows_by_team.setdefault(team_id, []).append((slug, league_id))
    mapping: Dict[int, FrozenSet[int]] = {}
    for team_id in ids:
        rows = rows_by_team.get(team_id)
        if not rows:
            mapping[team_id] = frozenset()
            continue
        newest = max(slug for slug, _ in rows)
        mapping[team_id] = frozenset(
            league_id for slug, league_id in rows if slug == newest
        )
    return mapping


def teams_currently_in(league: Union[int, League]):
    """The teams whose current league (D32) includes ``league`` (1 query).

    A team belongs to the league only when the league is among the leagues of
    the team's newest ``SeasonLeagueTeam`` season (by ``season__slug``): a team
    that moved from L1 (2023) to L2 (2024) is not returned for L1, and a league
    that registered an empty newer season keeps the teams that did not move.
    The D32 rule is one correlated subquery, not a Python loop, so the query
    count does not grow with the rows.
    """
    newest_slug = (
        SeasonLeagueTeam.objects.filter(teams=OuterRef("pk"))
        .order_by("-season__slug")
        .values("season__slug")[:1]
    )
    return (
        Team.objects.filter(
            seasonleagueteam__league_id=_pk(league),
            seasonleagueteam__season__slug=Subquery(newest_slug),
        )
        .distinct()
        .order_by("pk")
    )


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
