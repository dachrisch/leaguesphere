"""Player and team statistics of a league season.

One calculation serves the league dashboard and the statistics page. Player
numbers come from the game log. Team numbers come from finished games only, so
they match the standings and every per-game value has the same games behind it.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from gameevents.service.vocabulary import (
    INTERCEPTION,
    PAT1,
    PAT2,
    SAFETY_1,
    SAFETY_2,
    TOUCHDOWN,
)
from gamedays.models import Gameinfo, Gameresult, Team, TeamLog
from gamedays.service import league_table_hooks, roster_hooks
from gamedays.service.league_season import counted, season_gamedays, season_record
from gamedays.service.team_name_history import (
    NAME_HISTORY_PREFETCH,
    season_reference_date,
    team_name_as_of,
)

SCORING_POINTS = {
    TOUCHDOWN: 6,
    PAT1: 1,
    PAT2: 2,
    SAFETY_1: 1,
    SAFETY_2: 2,
}
STATISTIC_EVENTS = [*SCORING_POINTS, INTERCEPTION]


@dataclass(frozen=True)
class PlayerStat:
    label: str
    team_id: int
    team: str
    points: int
    touchdowns: int
    one_xp: int
    two_xp: int
    interceptions: int
    safeties: int


@dataclass(frozen=True)
class TeamStat:
    team_id: int
    team: str
    games: int
    points: int
    allowed: int
    touchdowns: int
    one_xp: int
    two_xp: int
    interceptions: int
    safeties: int

    def _per_game(self, value: int) -> float:
        return value / self.games if self.games else 0.0

    @property
    def points_per_game(self) -> float:
        return self._per_game(self.points)

    @property
    def allowed_per_game(self) -> float:
        return self._per_game(self.allowed)

    @property
    def interceptions_per_game(self) -> float:
        return self._per_game(self.interceptions)


@dataclass(frozen=True)
class LeagueStatistics:
    players: list[PlayerStat]
    teams: list[TeamStat]
    top_n: int
    show_names: bool


def top_players(
    players: list[PlayerStat], attr: str, n: int
) -> list[tuple[int, PlayerStat]]:
    """Players with a value above 0 up to competition rank ``n``, ties included."""
    ordered = sorted(
        (player for player in players if getattr(player, attr) > 0),
        key=lambda player: (-getattr(player, attr), player.label, player.team),
    )
    ranked = []
    rank = 0
    for position, player in enumerate(ordered, start=1):
        if position == 1 or getattr(player, attr) != getattr(
            ordered[position - 2], attr
        ):
            rank = position
        if rank > n:
            break
        ranked.append((rank, player))
    return ranked


def top_teams(
    teams: list[TeamStat], attr: str, n: int, ascending: bool = False
) -> list[TeamStat]:
    """The first ``n`` teams with games, by a per-game attribute, then name."""
    sign = 1 if ascending else -1
    return sorted(
        (team for team in teams if team.games > 0),
        key=lambda team: (sign * getattr(team, attr), team.team),
    )[:n]


def compute_league_statistics(league_name: str, year: int, actor) -> LeagueStatistics:
    """Statistics of the year's visible, counted gamedays of the league."""
    season = season_record(league_name, year, actor)
    settings = _statistic_settings(league_name, season.name) if season else {}
    show_names = league_table_hooks.show_player_names(settings)
    top_n = league_table_hooks.top_n_player(settings)
    if season is None:
        return LeagueStatistics([], [], top_n, show_names)

    gamedays = counted(season_gamedays(league_name, year, actor))
    logs = list(
        TeamLog.objects.filter(
            gameinfo__gameday__in=gamedays, event__in=STATISTIC_EVENTS
        )
        .exclude(isDeleted=True)
        .exclude(event__in=[PAT1, PAT2], value=0)
        .exclude(player__isnull=True)
        .exclude(team__isnull=True)
        .values(
            "gameinfo__gameday_id",
            "gameinfo__gameday__season__name",
            "gameinfo__status",
            "team_id",
            "player",
            "event",
        )
    )
    results = list(
        Gameresult.objects.filter(
            gameinfo__gameday__in=gamedays,
            gameinfo__status=Gameinfo.STATUS_COMPLETED,
            team__isnull=False,
        ).values("team_id", "fh", "sh", "pa")
    )
    names = _team_names({row["team_id"] for row in logs + results}, season)
    named_seasons = [
        name
        for name in sorted({log["gameinfo__gameday__season__name"] for log in logs})
        if (
            show_names
            if name == season.name
            else league_table_hooks.show_player_names(
                _statistic_settings(league_name, name)
            )
        )
    ]
    return LeagueStatistics(
        players=_player_stats(logs, names, _player_names(named_seasons)),
        teams=_team_stats(logs, results, names),
        top_n=top_n,
        show_names=show_names or bool(named_seasons),
    )


def _statistic_settings(league_name: str, season_name: str) -> dict:
    config = league_table_hooks.season_config(league_name, season_name)
    return league_table_hooks.season_statistic_settings(config) if config else {}


def _team_names(team_ids: set[int], season) -> dict[int, str]:
    """``{team_id: name}`` as of the season, as the standings render it."""
    if not team_ids:
        return {}
    on_date = season_reference_date(season)
    return {
        team.pk: team_name_as_of(team, on_date)
        for team in Team.objects.filter(pk__in=team_ids).prefetch_related(
            NAME_HISTORY_PREFETCH
        )
    }


def _player_names(season_names: list[str]) -> dict[tuple[int, int, int], str]:
    """``{(gameday_id, team_id, jersey): name}`` from those seasons' rosters."""
    names = {}
    for season_name in season_names:
        frame = roster_hooks.season_player_jersey_names(season_name)
        for row in frame.to_dict("records"):
            key = (row["gameday_id"], row["team_id"], row["gameday_jersey"])
            names[key] = f"{row['first_name']} {row['last_name']}"
    return names


def _event_fields(events: Counter) -> dict[str, int]:
    return {
        "touchdowns": events[TOUCHDOWN],
        "one_xp": events[PAT1],
        "two_xp": events[PAT2],
        "interceptions": events[INTERCEPTION],
        "safeties": events[SAFETY_1] + events[SAFETY_2],
    }


def _player_stats(logs, team_names, player_names) -> list[PlayerStat]:
    events_by_player: dict[tuple[int, str], Counter] = {}
    for log in logs:
        key = (log["gameinfo__gameday_id"], log["team_id"], log["player"])
        label = player_names.get(key, f"#{log['player']}")
        events_by_player.setdefault((log["team_id"], label), Counter())[
            log["event"]
        ] += 1
    players = [
        PlayerStat(
            label=label,
            team_id=team_id,
            team=team_names[team_id],
            points=sum(
                events[event] * points for event, points in SCORING_POINTS.items()
            ),
            **_event_fields(events),
        )
        for (team_id, label), events in events_by_player.items()
    ]
    return sorted(players, key=lambda p: (-p.points, p.team, p.label))


def _team_stats(logs, results, team_names) -> list[TeamStat]:
    events_by_team = {team_id: Counter() for team_id in team_names}
    for log in logs:
        if log["gameinfo__status"] == Gameinfo.STATUS_COMPLETED:
            events_by_team[log["team_id"]][log["event"]] += 1
    games, points, allowed = Counter(), Counter(), Counter()
    for result in results:
        team_id = result["team_id"]
        games[team_id] += 1
        points[team_id] += (result["fh"] or 0) + (result["sh"] or 0)
        allowed[team_id] += result["pa"] or 0
    teams = [
        TeamStat(
            team_id=team_id,
            team=name,
            games=games[team_id],
            points=points[team_id],
            allowed=allowed[team_id],
            **_event_fields(events_by_team[team_id]),
        )
        for team_id, name in team_names.items()
    ]
    return sorted(teams, key=lambda t: (-t.points, t.team))
