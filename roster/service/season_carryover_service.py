"""Guided carry-over of a roster into the next season (plan rev3 §3, rev2 §5).

Copying a roster by hand is the step that made teams start every season from
an empty list. ``preview`` offers last season's active players, preselected;
``apply`` writes the selection into the target season and reports what it did.

The target season is filled **idempotently**: a player who already has a row in
the target season is skipped, never duplicated, and a jersey number used twice
is reported instead of silently renumbered (a team decides its own numbers).
Every write is one bulk statement per table, so the cost does not grow with
the number of selected players.
"""

from dataclasses import dataclass
from typing import List, Optional

from django.db import transaction
from django.db.models import Q

from gamedays.models import Season
from roster.models import Playerlist
from roster.service.history_service import RosterHistoryService


def _pk(obj):
    """Accept a model instance or a primary key."""
    return obj if isinstance(obj, int) else obj.pk


@dataclass(frozen=True)
class CarryoverCandidate:
    """One source-season player the wizard can carry over.

    ``selected`` is the default the wizard shows; ``note`` explains why the
    player cannot be selected (empty when the player can be).
    """

    playerlist_id: int
    player_id: int
    first_name: str
    last_name: str
    jersey_number: Optional[int]
    selected: bool
    note: str


def _wanted_ids(ids):
    """The integer ids among ``ids``; a crafted non-numeric value is ignored."""
    wanted = set()
    for value in ids:
        try:
            wanted.add(int(value))
        except (TypeError, ValueError):
            continue
    return wanted


class SeasonCarryoverService:
    @staticmethod
    def source_season(team, target) -> Optional[Season]:
        """The latest prior season of the team (greatest slug < target's, 1 query)."""
        return (
            Season.objects.filter(
                seasonleagueteam__teams=_pk(team), slug__lt=target.slug
            )
            .order_by("-slug")
            .distinct()
            .first()
        )

    @staticmethod
    def source_seasons(team, target):
        """Every prior season the team could copy from, newest first (1 query).

        That is the seasons the team is *registered* in plus the seasons its own
        roster rows carry: a team whose 2024 squad exists but whose 2024
        `SeasonLeagueTeam` row was never created can still carry those players
        over (decision 2C). The default source stays the newest registered
        season, so nothing changes for a team whose data is complete.
        """
        return (
            Season.objects.filter(slug__lt=target.slug)
            .filter(
                Q(seasonleagueteam__teams=_pk(team)) | Q(roster_entries__team=_pk(team))
            )
            .order_by("-slug")
            .distinct()
        )

    @staticmethod
    def _candidates(team, target, source=None):
        """``(source season, candidates, jersey numbers in use)``.

        Three queries whatever the roster size: the source season, its active
        rows, and the target season's rows. ``source=None`` means the newest
        prior season; a season that is not prior (slug >= target's) is ignored.
        """
        newest = SeasonCarryoverService.source_season(team, target)
        if source is not None and source.slug >= target.slug:
            source = None
        source = source if source is not None else newest
        if source is None:
            return None, [], set()
        rows = (
            Playerlist.objects.filter(
                team=_pk(team), season=source, left_on__isnull=True
            )
            .select_related("player__person")
            .order_by("player__person__last_name", "player__person__first_name", "pk")
        )
        existing_players = set()
        used_numbers = set()
        for player_id, jersey_number, left_on in Playerlist.objects.filter(
            team=_pk(team), season=target
        ).values_list("player_id", "jersey_number", "left_on"):
            existing_players.add(player_id)
            if left_on is None and jersey_number is not None:
                used_numbers.add(jersey_number)
        candidates = []
        for row in rows:
            already_present = row.player_id in existing_players
            candidates.append(
                CarryoverCandidate(
                    playerlist_id=row.pk,
                    player_id=row.player_id,
                    first_name=row.player.person.first_name,
                    last_name=row.player.person.last_name,
                    jersey_number=row.jersey_number,
                    selected=not already_present,
                    note="Bereits in dieser Saison" if already_present else "",
                )
            )
        return source, candidates, used_numbers

    @staticmethod
    def preview(team, target, source=None) -> List[CarryoverCandidate]:
        """One candidate per active source-season player, preselected."""
        return SeasonCarryoverService._candidates(team, target, source)[1]

    @staticmethod
    def has_candidates(team, target) -> bool:
        """Whether a carry-over would offer anything (source season + 1 query)."""
        source = SeasonCarryoverService.source_season(team, target)
        if source is None:
            return False
        already_present = Playerlist.objects.filter(
            team=_pk(team), season=target
        ).values("player_id")
        return (
            Playerlist.objects.filter(
                team=_pk(team), season=source, left_on__isnull=True
            )
            .exclude(player_id__in=already_present)
            .exists()
        )

    @staticmethod
    @transaction.atomic
    def apply(team, target, ids, actor, joined_on, source=None) -> dict:
        """Create target-season rows for the selected candidates.

        Returns ``created``, ``skipped_existing``, ``skipped_conflict``,
        ``collisions`` (``(jersey_number, name)``) and ``source_season``.

        A concurrent double POST is serialised by taking a row lock on the
        target season first: ``select_for_update`` on the roster rows would lock
        nothing while the target is still empty, so two in-flight POSTs would
        both read an empty target and both insert. The second one waits for the
        first to commit, then sees the rows it created and counts them as
        already present. The lock is per target season, not across seasons.

        Known limitation, carried into Phase 3: ``Playerlist`` declares
        ``unique_team_jersey_number`` on ``(team, jersey_number)`` for active
        rows — team-wide, not season-scoped — while this method deliberately
        keeps the source season's rows active and copies their numbers into the
        target season. MariaDB silently skips a conditional unique constraint
        (``models.W036``), so the copy works there; a backend that enforces it
        would reject the second row with a duplicated number. The intended
        invariant is per-season; scoping the constraint is Phase 3.
        """
        # First statement inside the atomic block, deliberately: the season row
        # always exists, so this serialises concurrent carry-overs into the same
        # target before anything is read.
        Season.objects.select_for_update().get(pk=_pk(target))
        source, candidates, taken = SeasonCarryoverService._candidates(
            team, target, source
        )
        wanted = _wanted_ids(ids)
        skipped_existing = 0
        keep = []
        conflicts = []
        for candidate in candidates:
            if candidate.playerlist_id not in wanted:
                continue
            if not candidate.selected:
                skipped_existing += 1
                continue
            number = candidate.jersey_number
            if number is not None and number in taken:
                conflicts.append(candidate)
                continue
            if number is not None:
                taken.add(number)
            keep.append(candidate)
        created_rows = []
        if keep:
            Playerlist.objects.bulk_create(
                [
                    Playerlist(
                        team_id=_pk(team),
                        player_id=candidate.player_id,
                        jersey_number=candidate.jersey_number,
                        season=target,
                        joined_on=joined_on,
                        left_on=None,
                        left_reason="",
                    )
                    for candidate in keep
                ]
            )
            created_rows = list(
                Playerlist.objects.filter(
                    team=_pk(team),
                    season=target,
                    player_id__in=[candidate.player_id for candidate in keep],
                )
            )
            RosterHistoryService.record_many(
                actor=actor,
                action="season_carried_over",
                playerlists=created_rows,
                note=f"{source.name} übernommen",
            )
        return {
            "created": len(created_rows),
            "skipped_existing": skipped_existing,
            "skipped_conflict": len(conflicts),
            "collisions": [
                (
                    candidate.jersey_number,
                    f"{candidate.first_name} {candidate.last_name}",
                )
                for candidate in conflicts
            ],
            "source_season": source,
        }
