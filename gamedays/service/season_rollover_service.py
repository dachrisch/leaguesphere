"""Season rollover: copy a season's league/team assignments forward.

It replaces the admin's former ``duplicate_entry`` action (removed in R2-1): a
new season starts from last season's ``SeasonLeagueTeam`` rows instead of an
empty form. Copying is idempotent - running it twice creates nothing new and reports
the already-configured leagues as skipped.

``(season, league)`` is unique in the database (``unique_season_league_team``,
R2-1, which merged the historic duplicates). ``copy_league_teams`` inserts each
league in a savepoint and skips it when the insert hits the constraint: the
league is configured already, possibly by a concurrent request (double click).
It does not read the row first: inside the outer transaction a plain read uses
the transaction's snapshot (REPEATABLE READ on MySQL/MariaDB) and cannot see a
row committed meanwhile, while the unique check of the insert always does.
"""

from dataclasses import dataclass, field

from django.db import IntegrityError, transaction

from gamedays.models import Season, SeasonLeagueTeam


@dataclass(frozen=True)
class RolloverSummary:
    """Outcome of one copy run, rendered as the confirmation message."""

    created: int = 0
    skipped: int = 0
    # the league ids that got a row (what an audit records, R3-3)
    created_leagues: tuple = field(default=(), compare=False)


def previous_season(target: Season) -> Season | None:
    """The most recent season before ``target``, or ``None``.

    Seasons carry no dates, so "before" is the season *name* ordering used
    elsewhere in the codebase (``SeasonViewSet`` and
    ``LeagueTableRepository.get_seasons_for_league_slug`` order by ``-name``).
    ``pk`` breaks ties so the result is deterministic.
    """
    return Season.objects.filter(name__lt=target.name).order_by("-name", "-pk").first()


@transaction.atomic
def copy_league_teams(
    from_season: Season, to_season: Season, leagues=None
) -> RolloverSummary:
    """Copy ``SeasonLeagueTeam`` rows (and their teams) to ``to_season``.

    Leagues already configured for the target season are skipped, never
    overwritten - a staff member may have adjusted them by hand. ``leagues``
    limits the copy to those leagues (a league admin's, R3-3); ``None`` copies
    every league.
    """
    rows = SeasonLeagueTeam.objects.filter(season=from_season)
    if leagues is not None:
        rows = rows.filter(league__in=leagues)
    source_rows = (
        rows.select_related("league")
        .prefetch_related("teams")
        .order_by("league__name", "pk")
    )

    created = 0
    skipped = 0
    created_leagues = []
    for row in source_rows:
        # Insert-or-skip, see the module docstring: a row that exists, also one
        # a concurrent request committed after this transaction's snapshot,
        # fails the unique check and is skipped (R2-1).
        try:
            with transaction.atomic():
                assignment = SeasonLeagueTeam.objects.create(
                    season=to_season, league=row.league
                )
        except IntegrityError:
            skipped += 1
            continue
        assignment.teams.set(row.teams.all())
        created += 1
        created_leagues.append(row.league_id)

    return RolloverSummary(
        created=created, skipped=skipped, created_leagues=tuple(created_leagues)
    )
