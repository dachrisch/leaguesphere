import logging
from collections import defaultdict
from types import SimpleNamespace
from typing import List

from django.conf import settings
from django.db.models import Count, Subquery, OuterRef, F, Q
from django.db.models.functions import Coalesce
from django.utils import timezone

from gameevents.models import GameEvent, GameState
from gamedays.models import League, Gameday, Gameinfo, Gameresult, TeamLog
from gamedays.service import league_table_hooks, roster_hooks
from gamedays.service.fan_display import resolve_fan_displays
from gamedays.service.team_name_history import (
    former_names_from_rows,
    history_by_team_ids,
)
from gamedays.service.gameday_settings import SCHEDULED
from liveticker.api.serializers import LivetickerSerializer, TeamlogSerializer

logger = logging.getLogger(__name__)

# The two statuses that mean "this game is being played". Gameinfo.status also
# drives the live/upcoming/previous selection; the projection only refines the
# half shown for these games, it never changes which games are selected.
LIVE_STATUSES = ("1. Halbzeit", "2. Halbzeit")
PERIOD_STATUS = {1: "1. Halbzeit", 2: "2. Halbzeit"}


def resolve_gameday_ids(gameday_ids, league):
    """The gamedays a request can return, in the same way the service picks them.

    Shared with the ETag so the validator only touches the games that can be in
    this response instead of every Gameinfo row in the database.
    """
    if not league:
        leagues = League.objects.all()
    else:
        leagues = League.objects.filter(slug__in=league)
    # R0-3 (D29): the ticker is anonymous and shared, so a DRAFT gameday (an
    # unlocked one keeps its games) is never ticked, whoever asks.
    not_draft = Gameday.objects.exclude(status=Gameday.STATUS_DRAFT)
    if gameday_ids:
        visible = {
            str(pk)
            for pk in not_draft.filter(pk__in=gameday_ids).values_list("pk", flat=True)
        }
        return [pk for pk in gameday_ids if str(pk) in visible]
    date = settings.DEBUG_DATE if settings.DEBUG else timezone.localdate()
    return list(
        not_draft.filter(date=date, league__in=leagues).values_list("pk", flat=True)
    )


class LivetickerService:
    def __init__(
        self,
        league: List,
        games_with_all_ticks: List,
        gameday_ids: List,
        all_results: bool = False,
    ):
        self.number_of_ticks = 5
        self._init_gamedays(gameday_ids, league)
        self.games_with_all_ticks = games_with_all_ticks
        self.all_results = all_results

    def _init_gamedays(self, gameday_ids, league):
        self.gameday_ids = resolve_gameday_ids(gameday_ids, league)

    def get_liveticker_as_json(self):
        next_games_list = []
        for gameday_id in self.gameday_ids:
            filter_conditions = Q(gameday=gameday_id, status__in=LIVE_STATUSES)
            if self.all_results:
                # The v2 game-day page lists every finished and every still
                # scheduled game of the day; the legacy widget keeps its
                # single latest/upcoming slots.
                filter_conditions |= Q(gameday=gameday_id, gameFinished__isnull=False)
                filter_conditions |= Q(
                    gameday=gameday_id, status=Gameinfo.STATUS_PUBLISHED
                )
            else:
                filter_conditions |= self._get_upcoming_slot_filter(gameday_id)
                filter_conditions |= self._get_latest_slot_filter(gameday_id)
            next_games_list += self._get_all_live_games(filter_conditions)
        self._apply_event_projection(next_games_list)
        self._update_next_games_with_teamlog(next_games_list)
        self._apply_player_names(next_games_list)
        self._apply_fan_display_names(next_games_list)
        self._apply_formerly_names(next_games_list)
        # One reference instant per response: every tick and gameStarted
        # serializes against the same "now" for the UTC date resolution.
        return LivetickerSerializer(
            instance=next_games_list, many=True, ref_now=timezone.now()
        ).data

    @staticmethod
    def _fan_team(row, side):
        team_id = row.get(
            LivetickerSerializer.ID_HOME
            if side == "home"
            else LivetickerSerializer.ID_AWAY
        )
        if team_id is None:
            return None
        club_id = row.get(
            LivetickerSerializer.CLUB_HOME
            if side == "home"
            else LivetickerSerializer.CLUB_AWAY
        )
        if club_id is None:
            club = None
        else:
            club = SimpleNamespace(
                name=row.get(
                    LivetickerSerializer.CLUB_NAME_HOME
                    if side == "home"
                    else LivetickerSerializer.CLUB_NAME_AWAY
                )
                or "",
                display_name=row.get(
                    LivetickerSerializer.CLUB_DISPLAY_HOME
                    if side == "home"
                    else LivetickerSerializer.CLUB_DISPLAY_AWAY
                )
                or "",
            )
        return SimpleNamespace(
            pk=team_id,
            description=row.get(
                LivetickerSerializer.FULL_NAME_HOME
                if side == "home"
                else LivetickerSerializer.FULL_NAME_AWAY
            )
            or row.get(
                LivetickerSerializer.NAME_HOME
                if side == "home"
                else LivetickerSerializer.NAME_AWAY
            )
            or "",
            display_name=row.get(
                LivetickerSerializer.RAW_DISPLAY_HOME
                if side == "home"
                else LivetickerSerializer.RAW_DISPLAY_AWAY
            )
            or "",
            is_sg=bool(
                row.get(
                    LivetickerSerializer.IS_SG_HOME
                    if side == "home"
                    else LivetickerSerializer.IS_SG_AWAY
                )
            ),
            club_id=club_id,
            club=club,
            category=row.get(
                LivetickerSerializer.CATEGORY_HOME
                if side == "home"
                else LivetickerSerializer.CATEGORY_AWAY
            )
            or "",
        )

    def _apply_fan_display_names(self, next_games_list):
        """Resolve fan labels across the response through the shared hierarchy."""
        if not next_games_list:
            return
        teams = []
        by_game = {}
        for game in next_games_list:
            home = self._fan_team(game, "home")
            away = self._fan_team(game, "away")
            by_game[id(game)] = (home, away)
            if home is not None:
                teams.append(home)
            if away is not None:
                teams.append(away)
        displays = resolve_fan_displays(teams)
        for game in next_games_list:
            home, away = by_game[id(game)]
            game[LivetickerSerializer.FAN_NAME_HOME] = (
                displays[home.pk].full_name
                if home is not None and home.pk in displays
                else game.get(LivetickerSerializer.FULL_NAME_HOME)
                or game.get(LivetickerSerializer.NAME_HOME)
            )
            game[LivetickerSerializer.FAN_NAME_AWAY] = (
                displays[away.pk].full_name
                if away is not None and away.pk in displays
                else game.get(LivetickerSerializer.FULL_NAME_AWAY)
                or game.get(LivetickerSerializer.NAME_AWAY)
            )

    def _apply_formerly_names(self, next_games_list):
        """Attach the current-season "formerly …" hint, one query per feed."""
        if not next_games_list:
            return
        team_ids = set()
        for game in next_games_list:
            for key in (LivetickerSerializer.ID_HOME, LivetickerSerializer.ID_AWAY):
                if game.get(key) is not None:
                    team_ids.add(int(game[key]))
        histories = history_by_team_ids(sorted(team_ids))
        sides = (
            (
                LivetickerSerializer.ID_HOME,
                LivetickerSerializer.FULL_NAME_HOME,
                LivetickerSerializer.NAME_HOME,
                LivetickerSerializer.FORMERLY_HOME,
            ),
            (
                LivetickerSerializer.ID_AWAY,
                LivetickerSerializer.FULL_NAME_AWAY,
                LivetickerSerializer.NAME_AWAY,
                LivetickerSerializer.FORMERLY_AWAY,
            ),
        )
        for game in next_games_list:
            for id_key, full_key, name_key, target_key in sides:
                team_id = game.get(id_key)
                if team_id is None:
                    game[target_key] = ""
                    continue
                current = game.get(full_key) or game.get(name_key) or ""
                game[target_key] = ", ".join(
                    former_names_from_rows(current, histories.get(int(team_id), []))
                )

    def _apply_event_projection(self, next_games_list):
        """Take score/period from ``GameState`` for event-sourced live games.

        Ticks are deliberately *not* rebuilt from the feed: the projected
        ``TeamLog`` rows are the projection, and they carry the ordering
        (``created_time``), author, text vocabulary and timestamp the widget
        already renders. Re-deriving them from envelopes would be a second
        render path that could disagree with the row-based one during the
        transition.

        A game whose projection is flagged ``needs_reconciliation`` keeps the
        row-based value: the liveticker is public and must never show a 409 or
        blank a game because an official's undo could not be represented. One
        warning per request names the games -- not one per game, so a gameday
        with several flagged games does not flood the log.
        """

        if not next_games_list:
            return
        game_ids = [game[LivetickerSerializer.ID] for game in next_games_list]
        # Only a v2 event makes the log own the game. Shadow-only games stay
        # on the row-based legacy path after the cutover.
        event_game_ids = set(
            GameEvent.objects.filter(game_id__in=game_ids, source=GameEvent.Source.V2)
            .values_list("game_id", flat=True)
            .distinct()
        )
        if not event_game_ids:
            return
        states = {
            state["game_id"]: state
            for state in GameState.objects.filter(game_id__in=event_game_ids).values(
                "game_id",
                "score_home",
                "score_away",
                "period",
                "needs_reconciliation",
            )
        }
        flagged = []
        for game in next_games_list:
            state = states.get(game[LivetickerSerializer.ID])
            if state is None:
                continue
            if state["needs_reconciliation"]:
                flagged.append(game[LivetickerSerializer.ID])
                continue
            game[LivetickerSerializer.SCORE_HOME] = state["score_home"]
            game[LivetickerSerializer.SCORE_AWAY] = state["score_away"]
            if game["status"] in LIVE_STATUSES:
                game["status"] = PERIOD_STATUS.get(state["period"], game["status"])
        if flagged:
            logger.warning(
                "games %s need reconciliation; serving their TeamLog rows "
                "instead of the projection",
                ", ".join(str(game_id) for game_id in flagged),
            )

    def _update_next_games_with_teamlog(self, next_games_list):
        """Load the ticks for every selected game in one query.

        The list is capped per game (five by default, all when the client asks
        for a game), so the rows are fetched once for all games and then sliced
        in memory. The query count must not grow with the number of games.
        """
        if not next_games_list:
            return
        game_ids = [game["id"] for game in next_games_list]
        rows = (
            TeamLog.objects.filter(gameinfo_id__in=game_ids)
            .exclude(isDeleted=True)
            .order_by("gameinfo_id", "-created_time")
            # team_id is not serialized: the F7 name lookup maps a tick's
            # (team, jersey) to the gameday roster, and it rides this query.
            .values("gameinfo_id", "team_id", *TeamlogSerializer.ALL_VALUE_FIELDS)
        )
        by_game = defaultdict(list)
        for row in rows:
            by_game[row["gameinfo_id"]].append(row)
        for game in next_games_list:
            teamlog = by_game.get(game["id"], [])
            if game["id"] not in self.games_with_all_ticks:
                teamlog = teamlog[: self.number_of_ticks]
            game.update({LivetickerSerializer.TEAMLOG: teamlog})

    def _apply_player_names(self, next_games_list):
        """Put the last name next to a jersey only where the league opted in.

        F7 (#3203): the public ticker may show a player's name only after the
        league season set ``show_player_names_in_liveticker``. One config
        lookup covers the whole response; the roster snapshot is read once per
        opted-in gameday, never once per game. A jersey the snapshot does not
        list -- or lists twice with different names -- stays the number alone.
        """
        by_gameday = defaultdict(list)
        pairs = set()
        for game in next_games_list:
            ticks = game.get(LivetickerSerializer.TEAMLOG) or []
            if not any(
                tick.get(TeamlogSerializer.PLAYER) is not None for tick in ticks
            ):
                continue
            pair = (
                game.get(LivetickerSerializer.LEAGUE_ID),
                game.get(LivetickerSerializer.SEASON_ID),
            )
            if None in pair:
                continue
            pairs.add(pair)
            by_gameday[game[LivetickerSerializer.GAMEDAY]].append(game)
        if not by_gameday:
            return
        enabled = self._player_name_pairs(pairs)
        for gameday_id, games in by_gameday.items():
            first = games[0]
            pair = (
                first.get(LivetickerSerializer.LEAGUE_ID),
                first.get(LivetickerSerializer.SEASON_ID),
            )
            if pair not in enabled:
                continue
            ticks = [
                tick for game in games for tick in game[LivetickerSerializer.TEAMLOG]
            ]
            team_ids = {
                tick.get("team_id")
                for tick in ticks
                if tick.get(TeamlogSerializer.PLAYER) is not None
                and tick.get("team_id") is not None
            }
            if not team_ids:
                continue
            names = self._jersey_names(
                gameday_id, team_ids, first[LivetickerSerializer.SCHEDULED_DATE]
            )
            for tick in ticks:
                name = names.get(
                    (tick.get("team_id"), tick.get(TeamlogSerializer.PLAYER))
                )
                if name:
                    tick[TeamlogSerializer.PLAYER_NAME] = name

    @staticmethod
    def _player_name_pairs(pairs):
        """The league-season pairs whose ticker name switch is on."""
        configs = league_table_hooks.league_season_configs_for_pairs(sorted(pairs))
        return {
            (config.league_id, config.season_id)
            for config in configs
            if config.show_player_names_in_liveticker
        }

    @staticmethod
    def _jersey_names(gameday_id, team_ids, joined_before):
        """The gameday snapshot as ``(team id, jersey) -> last name``.

        One roster query for the gameday. A key listed with two different
        names is dropped: a wrong surname on a public tick is worse than none.
        """
        rows = roster_hooks.roster_rows(gameday_id, sorted(team_ids), joined_before)
        names = {}
        ambiguous = set()
        for row in rows:
            key = (row.playerlist.team_id, row.gameday_jersey)
            name = (row.playerlist.player.person.last_name or "").strip()
            if key in names and names[key] != name:
                ambiguous.add(key)
            else:
                names.setdefault(key, name)
        for key in ambiguous:
            names.pop(key, None)
        return {key: name for key, name in names.items() if name}

    def _get_all_live_games(self, filter_conditions):
        next_games = (
            Gameinfo.objects.filter(filter_conditions)
            .distinct()
            .annotate(
                id_home=self._get_gameresult_team_subquery(
                    is_home=True, team_column="team__id"
                ),
                id_away=self._get_gameresult_team_subquery(
                    is_home=False, team_column="team__id"
                ),
                name_home=self._get_gameresult_team_subquery(
                    is_home=True, team_column="team__name"
                ),
                full_name_home=self._get_gameresult_team_subquery(
                    is_home=True, team_column="team__description"
                ),
                name_away=self._get_gameresult_team_subquery(
                    is_home=False, team_column="team__name"
                ),
                full_name_away=self._get_gameresult_team_subquery(
                    is_home=False, team_column="team__description"
                ),
                raw_display_home=self._get_gameresult_team_subquery(
                    is_home=True, team_column="team__display_name"
                ),
                raw_display_away=self._get_gameresult_team_subquery(
                    is_home=False, team_column="team__display_name"
                ),
                is_sg_home=self._get_gameresult_team_subquery(
                    is_home=True, team_column="team__is_sg"
                ),
                is_sg_away=self._get_gameresult_team_subquery(
                    is_home=False, team_column="team__is_sg"
                ),
                club_home=self._get_gameresult_team_subquery(
                    is_home=True, team_column="team__club_id"
                ),
                club_away=self._get_gameresult_team_subquery(
                    is_home=False, team_column="team__club_id"
                ),
                club_display_home=self._get_gameresult_team_subquery(
                    is_home=True, team_column="team__club__display_name"
                ),
                club_display_away=self._get_gameresult_team_subquery(
                    is_home=False, team_column="team__club__display_name"
                ),
                club_name_home=self._get_gameresult_team_subquery(
                    is_home=True, team_column="team__club__name"
                ),
                club_name_away=self._get_gameresult_team_subquery(
                    is_home=False, team_column="team__club__name"
                ),
                category_home=self._get_gameresult_team_subquery(
                    is_home=True, team_column="team__category"
                ),
                category_away=self._get_gameresult_team_subquery(
                    is_home=False, team_column="team__category"
                ),
                score_home=self._get_gameresult_score_subquery(is_home=True),
                score_away=self._get_gameresult_score_subquery(is_home=False),
                logo_home=self._get_gameresult_team_subquery(
                    is_home=True, team_column="team__logo"
                ),
                logo_away=self._get_gameresult_team_subquery(
                    is_home=False, team_column="team__logo"
                ),
                fh_home=self._get_gameresult_half_subquery(is_home=True, column="fh"),
                sh_home=self._get_gameresult_half_subquery(is_home=True, column="sh"),
                fh_away=self._get_gameresult_half_subquery(is_home=False, column="fh"),
                sh_away=self._get_gameresult_half_subquery(is_home=False, column="sh"),
                gameday_name=F("gameday__name"),
                gameday_address=F("gameday__address"),
                # The notice comes along the same join: no per-game query.
                gameday_notice_kind=F("gameday__notice__kind"),
                gameday_notice_message=F("gameday__notice__message"),
                league_name=F("gameday__league__name"),
                scheduled_date=F("gameday__date"),
                tick_count=Coalesce(
                    Subquery(
                        TeamLog.objects.filter(gameinfo=OuterRef("id"))
                        .exclude(isDeleted=True)
                        .values("gameinfo")
                        .annotate(count=Count("pk"))
                        .values("count")[:1]
                    ),
                    0,
                ),
            )
            .order_by(f"-{SCHEDULED}")
            .values(
                *LivetickerSerializer.ALL_VALUE_FIELDS,
                *LivetickerSerializer.INTERNAL_VALUE_FIELDS,
            )
        )
        return list(next_games)

    # noinspection PyMethodMayBeStatic
    def _get_gameresult_score_subquery(self, is_home):
        return Subquery(
            Gameresult.objects.filter(gameinfo=OuterRef("id"), isHome=is_home)
            .annotate(score=(F("fh") + F("sh")))
            .values("score")[:1]
        )

    # noinspection PyMethodMayBeStatic
    def _get_gameresult_half_subquery(self, is_home, column):
        return Subquery(
            Gameresult.objects.filter(gameinfo=OuterRef("id"), isHome=is_home).values(
                column
            )[:1]
        )

    def _get_upcoming_slot_filter(self, gameday_id) -> Q:
        return self._get_slot_filter(gameday_id, True, SCHEDULED)

    def _get_latest_slot_filter(self, gameday_id) -> Q:
        return self._get_slot_filter(gameday_id, False, f"-{SCHEDULED}")

    # noinspection PyMethodMayBeStatic
    def _get_slot_filter(
        self, gameday_id: int, game_finished_is_null: bool, order_by: str
    ) -> Q:
        time_slot = (
            Gameinfo.objects.filter(
                gameday=gameday_id, gameFinished__isnull=game_finished_is_null
            )
            .order_by(order_by)
            .first()
        )
        return (
            Q(gameday=gameday_id, scheduled=time_slot.scheduled) if time_slot else Q()
        )

    # noinspection PyMethodMayBeStatic
    def _get_gameresult_team_subquery(self, is_home: bool, team_column: str):
        return Subquery(
            Gameresult.objects.filter(gameinfo=OuterRef("id"), isHome=is_home).values(
                team_column
            )[:1]
        )
