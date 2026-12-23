"""Guided carry-over of a team's season into the next one.

Copying a roster by hand is the step that made teams start every season from an
empty list. The wizard shows the **source season's squad** — everyone who was on
it, active or not — and copies the **active** ones:

- a player who left is shown as *nicht aktiv* with the reason, and **not copied**:
  they do not belong to the new season. Copying left rows forward would pile up
  old players year after year; bringing someone back means reactivating them in
  the season where they left;
- a player who never took part in a gameday (holiday, injury, late signing) is
  still carried over: the squad is the rows of the season, not only the ones the
  scorer saw.

The source is always **the last season the team had players in** — no picker. A
season the team is registered in but fielded nobody is skipped, so an empty
registration cannot hide the squad behind it.

The target season is filled **idempotently**: a player who already has a row in
the target season is skipped, never duplicated, and a jersey number used twice is
reported instead of silently renumbered. Every write is one bulk statement per
table, so the cost does not grow with the size of the squad.
"""

from dataclasses import dataclass, replace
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
    """One player of the source season's squad.

    ``left`` says the player has left the team: shown, never copied.
    ``left_reason_display`` is the human label of the reason ("Hat aufgehört
    zu spielen"), never the stored value ("retired").
    ``played`` says they appeared in a gameday of that season (a squad member on
    holiday still belongs to the squad). ``already_present`` says they already
    have a row in the target season (shown, never duplicated).
    """

    playerlist_id: int
    player_id: int
    first_name: str
    last_name: str
    jersey_number: Optional[int]
    joined_on: Optional[object]
    left_on: Optional[object]
    left_reason: str
    left_reason_display: str
    played: bool
    already_present: bool
    # 1..N over the players the copy will create, in table order. ``None`` for
    # a left player and for one already in the target season: they are shown,
    # not imported.
    import_number: Optional[int] = None
    # A sideline entry (Trainer, Physio, ...) is carried over with its role and
    # no jersey.
    sideline_role_id: Optional[int] = None
    sideline_role_name: str = ""

    @property
    def left(self) -> bool:
        return self.left_on is not None


class SeasonCarryoverService:
    @staticmethod
    def source_season(team, target) -> Optional[Season]:
        """The last prior season the team had players in (1 query).

        Rows or participations both count; a season the team is registered in but
        never fielded anybody in is skipped, so an empty registration cannot hide
        the squad behind it.

        Both terms are scoped subqueries over the team's own rows, not joins
        outward from ``Season``: joining every season to every roster row and
        participation multiplies the rows before ``DISTINCT`` discards them,
        which is what made this query take about a minute on a real season. The
        subqueries start from the indexed ``Playerlist.team`` /
        ``PlayerlistGameday.playerlist`` columns, so the work stays proportional
        to the team's rows.
        """
        team_id = _pk(team)
        tagged = Playerlist.objects.filter(team=team_id, season__isnull=False).values(
            "season_id"
        )
        played = PlayerlistGameday.objects.filter(
            playerlist__team=team_id, gameday__season__isnull=False
        ).values("gameday__season_id")
        return (
            Season.objects.filter(slug__lt=target.slug)
            .filter(Q(pk__in=tagged) | Q(pk__in=played))
            .order_by("-slug")
            .first()
        )

    @staticmethod
    def _played_playerlists(team, source):
        """The team's rows that took part in a gameday of ``source`` (1 query)."""
        return PlayerlistGameday.objects.filter(
            gameday__season=source, playerlist__team=_pk(team)
        ).values("playerlist_id")

    @staticmethod
    def _candidates(team, target, source):
        """``(candidates, jersey numbers in use in the target)``.

        The squad is the rows tagged with the season plus the rows that played
        it, active or left, sorted like the roster table: jersey number ascending
        with "no number" last.
        """
        existing_players = set()
        used_numbers = set()
        for player_id, jersey_number, left_on in Playerlist.objects.filter(
            team=_pk(team), season=target
        ).values_list("player_id", "jersey_number", "left_on"):
            existing_players.add(player_id)
            if left_on is None and jersey_number is not None:
                used_numbers.add(jersey_number)
        played_ids = set(
            SeasonCarryoverService._played_playerlists(team, source).values_list(
                "playerlist_id", flat=True
            )
        )
        rows = (
            Playerlist.objects.filter(team=_pk(team))
            .filter(Q(season=source) | Q(pk__in=played_ids))
            .select_related("player__person", "sideline_role")
            .distinct()
        )
        candidates = [
            CarryoverCandidate(
                playerlist_id=row.pk,
                player_id=row.player_id,
                first_name=row.player.person.first_name,
                last_name=row.player.person.last_name,
                jersey_number=row.jersey_number,
                joined_on=row.joined_on,
                left_on=row.left_on,
                left_reason=row.left_reason,
                left_reason_display=row.get_left_reason_display(),
                played=row.pk in played_ids,
                already_present=row.player_id in existing_players,
                sideline_role_id=row.sideline_role_id,
                sideline_role_name=(
                    row.sideline_role.name if row.sideline_role_id else ""
                ),
            )
            for row in rows
        ]
        # The importable squad first, then the rows already in the target season,
        # then the leavers, each group in jersey order ("no number" last). The
        # manager reads the table top-down: the numbered block is the copy.
        candidates.sort(
            key=lambda candidate: (
                candidate.left,
                candidate.already_present,
                candidate.jersey_number is None,
                candidate.jersey_number if candidate.jersey_number is not None else 0,
                candidate.last_name,
                candidate.first_name,
            )
        )
        number = 0
        for index, candidate in enumerate(candidates):
            if candidate.left or candidate.already_present:
                continue
            number += 1
            candidates[index] = replace(candidate, import_number=number)
        return candidates, used_numbers

    @staticmethod
    def preview(team, target, source=None) -> List[CarryoverCandidate]:
        """The source season's whole squad, active and left."""
        source = source or SeasonCarryoverService.source_season(team, target)
        if source is None:
            return []
        return SeasonCarryoverService._candidates(team, target, source)[0]

    @staticmethod
    def has_candidates(team, target, source=None) -> bool:
        """Whether the copy would create anything (source + 1 query).

        ``source`` may be passed in when the caller has already resolved it, so
        a page does not pay for :meth:`source_season` twice.
        """
        if source is None:
            source = SeasonCarryoverService.source_season(team, target)
        if source is None:
            return False
        candidates, _ = SeasonCarryoverService._candidates(team, target, source)
        return any(
            not candidate.left and not candidate.already_present
            for candidate in candidates
        )

    @staticmethod
    @transaction.atomic
    def apply(team, target, actor, joined_on, source=None) -> dict:
        """Copy the source season's active players into ``target``.

        Returns ``created``, ``skipped_existing``, ``skipped_left``,
        ``skipped_conflict``, ``collisions`` (``(jersey_number, name)``) and
        ``source_season``.

        A concurrent double POST is serialised by taking a row lock on the target
        season first: ``select_for_update`` on the roster rows would lock nothing
        while the target is still empty, so two in-flight POSTs would both read
        an empty target and both insert.
        """
        Season.objects.select_for_update().get(pk=_pk(target))
        source = source or SeasonCarryoverService.source_season(team, target)
        if source is None:
            return {
                "created": 0,
                "skipped_existing": 0,
                "skipped_left": 0,
                "skipped_conflict": 0,
                "collisions": [],
                "source_season": None,
            }
        candidates, taken = SeasonCarryoverService._candidates(team, target, source)
        keep = []
        conflicts = []
        skipped_existing = 0
        skipped_left = 0
        for candidate in candidates:
            if candidate.left:
                skipped_left += 1
                continue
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
                        sideline_role_id=candidate.sideline_role_id,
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
            "skipped_left": skipped_left,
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
