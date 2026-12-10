"""Season scoping for the player roster (plan rev2 §5).

``Season`` has no dates, so which season a team is in *now* is derived, never
stored: it is the newest season (by ``slug``) the team appears in. That rule
already exists in ``gamedays.service.season`` and this module delegates to it
instead of re-deriving league logic.

Everything here returns querysets or scalars and costs a fixed number of
queries, so a roster page never grows a query with the number of rows.
"""

from django.db.models import Q

from gamedays.models import Season
from gamedays.service.season import current_league_ids
from passcheck.models import Playerlist

# A season slug that is exactly a four-digit year: ``"2026"``, not ``"winter"``
# and not ``"saison-2026"``. Only then can a legacy (``season`` is NULL) row be
# attributed to it by ``joined_on`` year.
YEAR_SLUG_LENGTH = 4


def _pk(obj):
    """Accept a model instance or a primary key."""
    return obj if isinstance(obj, int) else obj.pk


def _plain_year(slug):
    """The year a plain four-digit ``slug`` spells, else ``None``."""
    if slug and len(slug) == YEAR_SLUG_LENGTH and slug.isdigit():
        return int(slug)
    return None


class RosterSeasonService:
    @staticmethod
    def seasons_for_team(team):
        """Every season the team appears in, newest slug first (1 query).

        A queryset: the page iterates it once for the selector.
        """
        return (
            Season.objects.filter(seasonleagueteam__teams=_pk(team))
            .order_by("-slug")
            .distinct()
        )

    @staticmethod
    def current_season(team):
        """The newest season the team appears in, else ``None`` (≤ 2 queries).

        The team has no league of its own, so its leagues are the ones
        ``gamedays.service.season.current_league_ids`` derives (1 query: the
        newest season it appears in). The current season is then the newest
        ``slug`` among those leagues' ``SeasonLeagueTeam`` rows (1 query) — the
        same rule as ``current_season(league)``, applied to the union.
        """
        league_ids = current_league_ids(team)
        if not league_ids:
            return None
        return (
            Season.objects.filter(seasonleagueteam__league_id__in=league_ids)
            .order_by("-slug")
            .distinct()
            .first()
        )

    @staticmethod
    def roster_for(team, season):
        """The roster of ``season`` as one queryset (1 query).

        Rows tagged with the season, **plus** legacy rows (``season`` is NULL)
        whose ``joined_on`` year is the season's slug, when that slug is a plain
        four-digit year. Filtering happens in SQL — no Python-side merging —
        because a legacy row must keep working after the backfill.
        """
        scope = Q(season=season)
        year = _plain_year(season.slug)
        if year is not None:
            scope |= Q(season__isnull=True, joined_on__year=year)
        return Playerlist.objects.filter(scope, team=_pk(team))
