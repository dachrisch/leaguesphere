"""Season scoping for the player roster (plan rev3 §3, rev2 §5).

Moved here from ``passcheck`` in Phase R2: the roster table is roster's now, so
the rule that decides which rows belong to a season lives next to it.

``Season`` has no dates, so which season a team is in *now* is derived, never
stored: it is **the newest season (by ``slug``) the team appears in**, i.e. the
newest season it has a ``SeasonLeagueTeam`` row in.

That is deliberately *not* the question ``gamedays.service.season`` answers for a
team. Its ``current_league_ids(team)`` / ``current_season(league)`` rank the
team's *league* (D32: a team has no league of its own, so its league is where it
plays in the newest season it appears in), and a league may already have
registered a season the team itself holds no row in — that season's roster is
empty, and the league-level answer is a rights rule, not a roster scope. The
roster shows the rows that exist, so it uses the team's own rows. The helpers
remain the delegation seam where they answer the question actually being asked
(``current_season(league)``, ``current_league_ids``); do not re-derive the
team-level answer from them.

Everything here returns querysets or scalars and costs a fixed number of
queries, so a roster page never grows a query with the number of rows.
"""

from django.db.models import Q

from gamedays.models import Season
from roster.models import Playerlist, PlayerlistGameday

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
        """The newest ``slug`` season the team appears in, else ``None`` (1 query).

        The team's own rows decide, so this is the first row of
        :meth:`seasons_for_team` — one rule, used by the roster page and by the
        legacy year URL alike. See the module docstring for why the answer is
        not ``gamedays.service.season``'s league-level rule.
        """
        return RosterSeasonService.current_of(
            list(RosterSeasonService.seasons_for_team(team))
        )

    @staticmethod
    def current_of(seasons):
        """The current season of an evaluated :meth:`seasons_for_team` list.

        That queryset is ordered newest ``slug`` first, so the current season is
        simply its first row; ``None`` when the team appears in no season. The
        rule is stated here once, so a caller that needs the selector list too
        (the roster page) does not pay for the same query twice.
        """
        return seasons[0] if seasons else None

    @staticmethod
    def newest_seasons(rows):
        """``{owner_id: (season_id, slug)}`` choosing the newest slug per owner.

        ``rows`` are ``(owner_id, season_id, slug)`` tuples from a single
        ``SeasonLeagueTeam`` query (the club page). The same newest-slug rule
        as :meth:`current_season`, applied in one pass without a query per
        team.
        """
        newest = {}
        for owner_id, season_id, slug in rows:
            if owner_id not in newest or slug > newest[owner_id][1]:
                newest[owner_id] = (season_id, slug)
        return newest

    @staticmethod
    def season_scope(season):
        """The ``Q`` of the rows that belong to ``season`` (no query).

        Rows *tagged* with the season, rows that took part in a gameday of it,
        and legacy rows (``season`` is NULL) joined in the season's year when
        its slug is a plain four-digit year. One rule, shared by
        :meth:`roster_for` and any page that aggregates a season's roster
        across teams (the club detail page).
        """
        scope = Q(season=season) | Q(
            pk__in=PlayerlistGameday.objects.filter(gameday__season=season).values(
                "playerlist_id"
            )
        )
        year = _plain_year(season.slug)
        if year is not None:
            scope |= Q(season__isnull=True, joined_on__year=year)
        return scope

    @staticmethod
    def roster_for(team, season):
        """The roster of ``season`` as one queryset (1 query).

        Rows tagged with the season, **plus** the rows that played a gameday of
        that season, **plus** legacy rows (``season`` is NULL) whose ``joined_on``
        year is the season's slug, when that slug is a plain four-digit year.
        Filtering happens in SQL — no Python-side merging — because a legacy row
        must keep working after the backfill.

        The participation term is what keeps a long-serving player visible: a row
        whose ``season`` is the one the player *joined* in (2024) would otherwise
        disappear from every later season's page, even while the player is on the
        field in that season. ``pk__in`` keeps the outer query free of the
        gameday join, so a row with no participations is not dropped and the
        per-league counters are untouched.
        """
        return Playerlist.objects.filter(
            RosterSeasonService.season_scope(season), team=_pk(team)
        )
