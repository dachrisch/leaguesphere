"""Reading the roster: the management page, the games list, and the core port.

Moved out of ``passcheck`` in Phase R2. Three readers live here, all over
roster's own tables:

- :meth:`RosterService.get_roster` builds the roster page context for one season;
- :meth:`RosterService.player_gamedays` builds the "games this player played"
  page;
- :meth:`RosterService.roster_for_gameday` answers the ``core.roster_port``
  question passcheck's verification asks. Its row shape is the *transitional*
  contract documented in :mod:`core.roster_port`, so the verification wire
  format did not change when ownership moved.

Every method costs a fixed number of queries, so a page never grows a query with
the number of rows.
"""

import datetime

from django.db.models import Count, Exists, IntegerField, OuterRef, Q, Subquery, Value

from core.roster_port import BannedPlayerSelected
from gamedays.models import Gameday, Team
from gamedays.service.team_permission import UserRequestPermission
from roster.models import (
    PassNumberChangeRequest,
    Playerlist,
    PlayerlistGameday,
    PlayerlistTransfer,
    SidelinePresence,
)
from roster.serializers import ROW_FIELDS, RosterRowSerializer
from roster.service.roster_season_service import RosterSeasonService
from roster.service.season_carryover_service import SeasonCarryoverService
from roster.service.transfer_ban_service import BanQuery

PLAYER_GAMEDAY_FIELDS = ("gameday__date", "gameday__name", "id")


class TeamData(dict):
    def __init__(self, name, roster, validator):
        roster = sorted(
            roster,
            key=lambda x: (
                x.get("jersey_number") is None,
                x.get("jersey_number", 100),
            ),
        )
        super().__init__(name=name, roster=roster, validator=validator)


def _get_team(team_id):
    """A team by primary key or by name (the account name), or ``None``."""
    from gamedays.service.team_name_history import find_team_by_short_name

    if isinstance(team_id, str):
        return find_team_by_short_name(team_id)
    try:
        return Team.objects.select_related("club").get(pk=team_id)
    except Team.DoesNotExist:
        return None


def _is_selected(gameday_id):
    if gameday_id is None:
        return Value(False)
    return Exists(
        PlayerlistGameday.objects.filter(playerlist=OuterRef("id"), gameday=gameday_id)
    )


def _gameday_jersey(gameday_id):
    return Subquery(
        PlayerlistGameday.objects.filter(
            playerlist=OuterRef("id"), gameday=gameday_id
        ).values("gameday_jersey")
    )


class RosterService:
    def __init__(self, user_permission=None):
        self.user_permission = user_permission or UserRequestPermission()

    # -- management page ---------------------------------------------------

    def get_roster(self, team_id, season=None):
        """The roster of one season (plan Phase 2, §5).

        ``season`` is a ``Season`` or ``None``. ``None`` means *the team's
        current season* — ``RosterSeasonService.current_season(team)``, the
        newest season the team appears in, the same method the legacy year URL
        redirects through. Only a team without any season at all falls back to
        the legacy "current calendar year" roster, and then renders without a
        season selector.

        The rows stay one query: the season scope is a filter, not a Python
        merge.
        """
        team = _get_team(team_id)
        if team is None:
            raise ValueError(f"Team {team_id} not found")
        seasons = list(RosterSeasonService.seasons_for_team(team))
        selected = (
            season if season is not None else RosterSeasonService.current_of(seasons)
        )
        year = None if selected is not None else datetime.date.today().year
        if selected is None:
            league_scope = Q(gamedays__date__year=year)
            rows = Playerlist.objects.filter(
                team=team, joined_on__year__lte=year
            ).filter(Q(left_on__isnull=True) | Q(left_on__year__gte=year))
            # The league columns are the leagues the team *played* this year;
            # the roster itself keeps a row that has no gameday yet.
            league_rows = rows.filter(gamedays__date__year=year)
        else:
            league_scope = Q(gamedays__season=selected)
            rows = RosterSeasonService.roster_for(team, selected)
            league_rows = rows
        all_leagues = (
            league_rows.exclude(gamedays__league__name=None)
            .distinct()
            .values("gamedays__league", "gamedays__league__name")
        )
        league_annotations = {
            f'{league["gamedays__league"]}': Count(
                "gamedays__league",
                filter=(Q(gamedays__league=league["gamedays__league"]) & league_scope),
            )
            for league in all_leagues
        }
        roster = rows.annotate(
            **league_annotations,
            is_selected=_is_selected(None),
            gameday_jersey=_gameday_jersey(None),
            has_pending_change=Exists(
                PassNumberChangeRequest.objects.filter(
                    player_id=OuterRef("player_id"), status="pending"
                )
            ),
            has_approved_transfer=Exists(
                PlayerlistTransfer.objects.filter(
                    current_team_id=OuterRef("pk"), status="approved"
                )
            ),
        ).values(
            *ROW_FIELDS,
            "player_id",
            "has_pending_change",
            "has_approved_transfer",
            *list(league_annotations.keys()),
        )
        roster_rows = list(roster)
        team_data = TeamData(
            name=team.description,
            roster=RosterRowSerializer(
                instance=roster_rows,
                is_staff=self.user_permission.is_user_or_staff(),
                context={"all_leagues": list(all_leagues)},
                many=True,
            ).data,
            validator="",
        )
        # Bans are per player, shown on the row: one batched query pass, so the
        # page keeps a flat query count however many rows carry a ban.
        today = datetime.date.today()
        player_of_row = {row["id"]: row["player_id"] for row in roster_rows}
        bans = BanQuery.bans_for_players(set(player_of_row.values()), today)
        for row in team_data["roster"]:
            row["ban"] = bans.get(player_of_row.get(row["id"]))
        # The page splits the two kinds: a sideline entry (Trainer, Physio, ...)
        # is not a player and never counts as one.
        team_data["sideline"] = [
            row for row in team_data["roster"] if row["sideline_role"] is not None
        ]
        team_data["roster"] = [
            row for row in team_data["roster"] if row["sideline_role"] is None
        ]
        carryover_source = None
        if (
            selected is not None
            and not team_data["roster"]
            and self.user_permission.is_user_or_staff()
        ):
            # Resolve the source once and hand it to the candidate check: the
            # empty-season banner used to run the same query twice.
            source = SeasonCarryoverService.source_season(team, selected)
            if source is not None and SeasonCarryoverService.has_candidates(
                team, selected, source=source
            ):
                carryover_source = source
        return {
            "is_user_or_staff": self.user_permission.is_user_or_staff(),
            "all_leagues": list(all_leagues),
            "team": team_data,
            # The Team row the view needs for an object-bound decision (R6-7);
            # the template gets the serialized TeamData under "team".
            "team_row": team,
            "team_id": team_id,
            "seasons": seasons,
            "season": selected,
            "is_current_season": selected is None
            or (bool(seasons) and selected.pk == seasons[0].pk),
            "season_year": year,
            "carryover_source": carryover_source,
        }

    # -- games list --------------------------------------------------------

    def player_gamedays(self, player_id):
        """Every gameday of one player, grouped by league.

        The player's history spans roster rows (a transfer closes one row and
        opens another for the same ``Player``), so the participations are
        collected by ``player_id`` over a subquery on the row, not by row: the
        old row's gamedays stay in the list after a transfer.
        """
        player = Playerlist.objects.filter(id=player_id)
        player_ids = player.values("player_id")
        all_gamedays = PlayerlistGameday.objects.filter(
            playerlist__player_id__in=player_ids
        )
        all_leagues = all_gamedays.values_list(
            "gameday__league__name", flat=True
        ).distinct()
        all_years = all_gamedays.values_list(
            "gameday__date__year", flat=True
        ).distinct()
        all_gamedays = all_gamedays.order_by("gameday__league", "gameday__date")
        league_list = []
        for current_league in all_leagues:
            league_rows = all_gamedays.filter(
                gameday__league__name=current_league
            ).select_related("gameday")
            league_list.append(
                {
                    "league_name": current_league,
                    "gamedays": [
                        {
                            "id": link.gameday_id,
                            "name": link.gameday.name,
                            "date": link.gameday.date.strftime("%d.%m.%Y"),
                        }
                        for link in league_rows
                    ],
                }
            )
        player_values = player.annotate(
            gameday_jersey=Value(None, output_field=IntegerField()),
            is_selected=Value(False),
        ).values(*ROW_FIELDS)
        team = player.first().team
        return {
            "years": all_years,
            "team": team.description,
            "team_id": team.id,
            "player": RosterRowSerializer(
                instance=player_values,
                is_staff=self.user_permission.is_user_or_staff(),
                many=True,
            ).data[0],
            "entries": league_list,
        }

    # -- the core port -----------------------------------------------------

    def roster_for_gameday(
        self, team_id, gameday_id, count_league_ids=(), on_date=None
    ):
        """The players available on a gameday, with the verification inputs.

        The filters are verification's, not the page's: a player must have joined
        by the gameday and must not have left before it. ``count_league_ids``
        adds that league's gameday count per player (the gameday itself
        excluded), which is what the verification API reports per league.
        """
        on_date = on_date or Gameday.objects.get(pk=gameday_id).date
        annotations = {
            str(league_id): Count(
                "gamedays__league",
                filter=(Q(gamedays__league=league_id) & ~Q(gamedays=gameday_id)),
            )
            for league_id in count_league_ids
        }
        rows = (
            Playerlist.objects.filter(team_id=team_id, joined_on__lte=on_date)
            .filter(Q(left_on__isnull=True) | Q(left_on__gt=on_date))
            .annotate(
                **annotations,
                is_selected=_is_selected(gameday_id),
                gameday_jersey=_gameday_jersey(gameday_id),
                sideline_present=Exists(
                    SidelinePresence.objects.filter(
                        playerlist=OuterRef("id"),
                        gameday=gameday_id,
                        present=True,
                    )
                ),
            )
            .values(
                *ROW_FIELDS,
                "player__id",
                "sideline_present",
                *list(annotations.keys()),
            )
        )
        return list(rows)

    def active_bans(self, team_id, on_date, player_ids=None):
        """Active bans of a team's players on ``on_date``: player id -> message."""
        return BanQuery.active_bans(team_id, on_date, player_ids)

    @staticmethod
    def _refuse_banned(gameday_id, playerlist_ids):
        """Refuse a banned player for the gameday (Phase 5).

        The React passcheck locks the selection; this is the server side of
        the same rule, so a stale tab or a direct PUT cannot slip a ban
        through. Only submitted ids are judged: unchecking a banned player
        stays possible.
        """
        playerlist_ids = list(playerlist_ids)
        if not playerlist_ids:
            return
        on_date = Gameday.objects.get(pk=gameday_id).date
        rows = list(
            Playerlist.objects.filter(pk__in=playerlist_ids).values_list(
                "player_id",
                "player__person__first_name",
                "player__person__last_name",
            )
        )
        bans = BanQuery.bans_for_players(
            {player_id for player_id, _, _ in rows}, on_date
        )
        if not bans:
            return
        names = {player_id: f"{first} {last}" for player_id, first, last in rows}
        entries = [(names[player_id], message) for player_id, message in bans.items()]
        raise BannedPlayerSelected(
            "; ".join(f"{name}: {message}" for name, message in entries),
            entries=entries,
        )

    @staticmethod
    def _refuse_banned_selection(gameday_id, selections):
        RosterService._refuse_banned(
            gameday_id, [selection["id"] for selection in selections]
        )

    def set_sideline_presence(self, team_ids, gameday_id, entries):
        """Replace the sideline presence of ``team_ids`` on one gameday.

        ``entries`` are ``{"id": playerlist id, "present": bool}``. Rows outside
        these teams or without a sideline role are ignored (a crafted payload
        cannot write another team's presence), a banned entry cannot be ticked,
        and the whole set is replaced, so a re-submitted PUT is idempotent.
        """
        entries = list(entries or [])
        # One answer per entry: a duplicated id keeps its last value instead of
        # tripping the unique constraint.
        by_id = {}
        for entry in entries:
            by_id[entry["id"]] = entry
        entries = list(by_id.values())
        valid = {}
        if entries:
            valid = {
                row["id"]: row
                for row in Playerlist.objects.filter(
                    pk__in=[entry["id"] for entry in entries],
                    team_id__in=team_ids,
                    sideline_role__isnull=False,
                ).values("id", "player_id")
            }
        present_ids = [
            entry["id"]
            for entry in entries
            if entry.get("present") and entry["id"] in valid
        ]
        self._refuse_banned(gameday_id, present_ids)
        SidelinePresence.objects.filter(
            playerlist__team_id__in=team_ids, gameday_id=gameday_id
        ).delete()
        SidelinePresence.objects.bulk_create(
            [
                SidelinePresence(
                    playerlist_id=entry["id"],
                    gameday_id=gameday_id,
                    present=bool(entry.get("present")),
                )
                for entry in entries
                if entry["id"] in valid
            ]
        )

    def set_gameday_selection(self, team_ids, gameday_id, selections, actor=None):
        """Replace the participation rows of ``team_ids`` on one gameday.

        Every selected player gets one ``PlayerlistGameday`` row carrying the
        jersey worn that day. Clearing first is what makes a re-submitted
        selection idempotent (the verification PUT replaces, it never appends).
        """
        selections = list(selections)
        self._refuse_banned_selection(gameday_id, selections)
        PlayerlistGameday.objects.filter(
            playerlist__team_id__in=team_ids, gameday_id=gameday_id
        ).delete()
        PlayerlistGameday.objects.bulk_create(
            [
                PlayerlistGameday(
                    playerlist_id=selection["id"],
                    gameday_id=gameday_id,
                    gameday_jersey=selection["jersey_number"],
                )
                for selection in selections
            ]
        )
