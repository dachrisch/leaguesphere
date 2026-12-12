"""Guided carry-over of a team's season into the next one.

Copying a roster by hand is the step that made teams start every season from an
empty list. The wizard carries the season's **active squad** over — no
selection, and **never a player who left**:

- a player who left does not belong to the new season; the manager reactivates
  them in the season where they left if they come back. Copying every left row
  forward would pile up old players year after year (in ten years more left rows
  than active ones) and turn the roster into noise;
- a player who never took part in a gameday (holiday, injury, late signing) is
  still carried over: the squad is the rows of the season, not only the ones the
  scorer saw.

The target season is filled **idempotently**: a player who already has a row in
the target season is skipped, never duplicated, and a jersey number used twice
is reported instead of silently renumbered. Every write is one bulk statement
per table, so the cost does not grow with the size of the squad.
"""

from dataclasses import dataclass
from typing import List, Optional

from django.db import transaction
from django.db.models import Q

from gamedays.models import Season
from roster.models import Playerlist, PlayerlistGameday
from roster.service.history_service import RosterHistoryService


def _pk(obj):
    """Accept a model instance or a primary key."""
    return obj if isinstance(obj, int) else obj.pk


@dataclass(frozen=True)
class CarryoverCandidate:
    """One active player of the source season.

    ``played`` says whether the player appeared in a gameday of that season; the
    copy takes both (a squad member on holiday still belongs to the squad).
    ``already_present`` says whether the player already has a row in the target
    season (shown, never duplicated).
    """

    playerlist_id: int
    player_id: int
    first_name: str
    last_name: str
    jersey_number: Optional[int]
    played: bool
    already_present: bool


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
        ``SeasonLeagueTeam`` row was never created can still carry those players
        over. The default source stays the newest registered season.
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
    def _resolve_source(team, target, source):
        """The season to copy from: the chosen one, else the newest prior."""
        if source is not None and source.slug < target.slug:
            return source
        return SeasonCarryoverService.source_season(team, target)

    @staticmethod
    def _played_players(team, source):
        """Player ids that took part in a gameday of ``source`` (1 query).

        "Played" is the roster rule (``RosterSeasonService.roster_for``): a row
        carries the season a player *joined* in, so the participation is what
        says who was actually on the field that season.
        """
        return PlayerlistGameday.objects.filter(
            gameday__season=source, playerlist__team=_pk(team)
        ).values("playerlist_id")

    @staticmethod
    def _candidates(team, target, source=None):
        """``(source season, candidates, jersey numbers in use in the target)``."""
        source = SeasonCarryoverService._resolve_source(team, target, source)
        if source is None:
            return None, [], set()
        existing_players = set()
        used_numbers = set()
        for player_id, jersey_number, left_on in Playerlist.objects.filter(
            team=_pk(team), season=target
        ).values_list("player_id", "jersey_number", "left_on"):
            existing_players.add(player_id)
            if left_on is None and jersey_number is not None:
                used_numbers.add(jersey_number)
        played = set(
            SeasonCarryoverService._played_players(team, source).values_list(
                "playerlist_id", flat=True
            )
        )
        # The squad is the rows of the season plus the rows that played it: a
        # player carried over last season but never fielded is tagged with it, a
        # long-serving player is tagged with the season they joined.
        rows = (
            Playerlist.objects.filter(team=_pk(team), left_on__isnull=True)
            .filter(Q(season=source) | Q(pk__in=played))
            .select_related("player__person")
            .order_by("player__person__last_name", "player__person__first_name", "pk")
            .distinct()
        )
        candidates = [
            CarryoverCandidate(
                playerlist_id=row.pk,
                player_id=row.player_id,
                first_name=row.player.person.first_name,
                last_name=row.player.person.last_name,
                jersey_number=row.jersey_number,
                played=row.pk in played,
                already_present=row.player_id in existing_players,
            )
            for row in rows
        ]
        return source, candidates, used_numbers

    @staticmethod
    def preview(team, target, source=None) -> List[CarryoverCandidate]:
        """Every active player of the source season, played or not."""
        return SeasonCarryoverService._candidates(team, target, source)[1]

    @staticmethod
    def has_candidates(team, target) -> bool:
        """Whether the copy would create anything (source + 1 query)."""
        source, candidates, _ = SeasonCarryoverService._candidates(team, target)
        return any(not candidate.already_present for candidate in candidates)

    @staticmethod
    @transaction.atomic
    def apply(team, target, actor, joined_on, source=None) -> dict:
        """Copy every active player of the source season into ``target``.

        Returns ``created``, ``skipped_existing``, ``skipped_conflict``,
        ``collisions`` (``(jersey_number, name)``) and ``source_season``.

        A concurrent double POST is serialised by taking a row lock on the target
        season first: ``select_for_update`` on the roster rows would lock nothing
        while the target is still empty, so two in-flight POSTs would both read
        an empty target and both insert.
        """
        Season.objects.select_for_update().get(pk=_pk(target))
        source, candidates, taken = SeasonCarryoverService._candidates(
            team, target, source
        )
        keep = []
        conflicts = []
        skipped_existing = 0
        for candidate in candidates:
            if candidate.already_present:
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
