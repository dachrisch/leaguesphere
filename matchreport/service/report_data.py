"""Read model of a gameday for the match report pages and print views.

One query per table, whatever the number of games; the rows are grouped here.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, time

from gameevents.service.vocabulary import PENALTY
from gamedays.models import (
    Gameday,
    Gameinfo,
    GameOfficial,
    Gameresult,
    GameSetup,
    TeamLog,
)
from matchreport.service.licenses import annotate_licenses, expired_on
from officials.service.officials_compliance_service import (
    GamedayComplianceStatus,
    compute_gameday_officials_compliance,
)

POSITION_ORDER = {
    "Referee": 0,
    "Down Judge": 1,
    "Field Judge": 2,
    "Side Judge": 3,
    "Scorecard Judge": 4,
}


@dataclass
class PlayerRow:
    jersey: int
    name: str
    pass_number: str
    year_of_birth: int | None
    sex: str
    lent_from: str = ""


@dataclass
class OfficialRow:
    game_official_id: int
    official_id: int | None
    position: str
    team: str
    name: str
    license: str
    license_expired_on: date | None


@dataclass
class PenaltyRow:
    half: int
    time: time
    team: str
    player: int | None
    penalty: str


@dataclass
class TeamSide:
    team_id: int | None
    name: str
    fh: int | None
    sh: int | None
    total: int | None
    captain: str
    penalties_fh: int
    penalties_sh: int


@dataclass
class GameReport:
    gameinfo_id: int
    number: int
    scheduled: time
    field: int
    status: str
    started: time | None
    finished: time | None
    officiating_team: str
    home: TeamSide
    away: TeamSide
    note: str
    officials: list[OfficialRow]
    penalties: list[PenaltyRow]
    violations: list[str]


@dataclass
class GamedayReport:
    gameday: Gameday
    games: list[GameReport]
    compliance: GamedayComplianceStatus

    def game(self, gameinfo_id: int) -> GameReport | None:
        return next((g for g in self.games if g.gameinfo_id == gameinfo_id), None)


def load_gameday_report(gameday: Gameday, *, rosters: bool) -> GamedayReport:
    gameinfos = Gameinfo.objects.filter(gameday=gameday).select_related("officials")
    results = _results_by_side(gameday)
    setups = _setups(gameday)
    officials = _officials(gameday)
    penalties = _penalties(gameday)
    compliance = compute_gameday_officials_compliance([gameday.pk])[gameday.pk]

    games = []
    for number, gameinfo in enumerate(
        gameinfos.order_by("scheduled", "field", "pk"), start=1
    ):
        setup = setups.get(gameinfo.pk)
        game_penalties = penalties.get(gameinfo.pk, [])
        games.append(
            GameReport(
                gameinfo_id=gameinfo.pk,
                number=number,
                scheduled=gameinfo.scheduled,
                field=gameinfo.field,
                status=gameinfo.status,
                started=gameinfo.gameStarted,
                finished=gameinfo.gameFinished,
                officiating_team=gameinfo.officials.description,
                home=_team_side(
                    results.get((gameinfo.pk, True)),
                    setup.homeCaptain if setup else "",
                    game_penalties,
                ),
                away=_team_side(
                    results.get((gameinfo.pk, False)),
                    setup.awayCaptain if setup else "",
                    game_penalties,
                ),
                note=(setup.note or "") if setup else "",
                officials=officials.get(gameinfo.pk, []),
                penalties=[_penalty_row(log) for log in game_penalties],
                violations=compliance.game_violations.get(gameinfo.pk, []),
            )
        )

    return GamedayReport(gameday=gameday, games=games, compliance=compliance)


def _team_name(team) -> str:
    return team.description if team else ""


def _results_by_side(gameday: Gameday) -> dict:
    results = {}
    for result in (
        Gameresult.objects.filter(gameinfo__gameday=gameday)
        .select_related("team")
        .order_by("pk")
    ):
        results.setdefault((result.gameinfo_id, result.isHome), result)
    return results


def _setups(gameday: Gameday) -> dict:
    setups = {}
    for setup in GameSetup.objects.filter(gameinfo__gameday=gameday).order_by("pk"):
        setups.setdefault(setup.gameinfo_id, setup)
    return setups


def _officials(gameday: Gameday) -> dict:
    game_officials = annotate_licenses(
        GameOfficial.objects.filter(gameinfo__gameday=gameday).select_related(
            "official__team"
        ),
        gameday.date,
    ).order_by("pk")

    rows = defaultdict(list)
    for game_official in game_officials:
        rows[game_official.gameinfo_id].append(_official_row(game_official))
    for game_rows in rows.values():
        # stable: equal positions keep their pk order
        game_rows.sort(
            key=lambda row: POSITION_ORDER.get(row.position, len(POSITION_ORDER))
        )
    return rows


def _official_row(game_official) -> OfficialRow:
    official = game_official.official
    license_name = game_official.latest_license
    return OfficialRow(
        game_official_id=game_official.pk,
        official_id=game_official.official_id,
        position=game_official.position,
        team=_team_name(official.team) if official else "",
        name=game_official.name or "",
        license=license_name or "",
        license_expired_on=(
            None
            if license_name
            else expired_on(game_official.last_started_license_date)
        ),
    )


def _penalties(gameday: Gameday) -> dict:
    penalties = defaultdict(list)
    for log in (
        TeamLog.objects.filter(
            gameinfo__gameday=gameday, isDeleted=False, event=PENALTY
        )
        .select_related("team")
        .order_by("half", "created_time", "pk")
    ):
        penalties[log.gameinfo_id].append(log)
    return penalties


def _penalty_row(log: TeamLog) -> PenaltyRow:
    return PenaltyRow(
        half=log.half,
        time=log.created_time,
        team=_team_name(log.team),
        player=log.player,
        penalty=log.input or "",
    )


def _team_side(result, captain: str, penalties: list) -> TeamSide:
    team_id = result.team_id if result else None
    fh = result.fh if result else None
    sh = result.sh if result else None
    # a penalty without a team belongs to neither side
    halves = [log.half for log in penalties if team_id and log.team_id == team_id]
    return TeamSide(
        team_id=team_id,
        name=_team_name(result.team) if result else "",
        fh=fh,
        sh=sh,
        total=None if fh is None and sh is None else (fh or 0) + (sh or 0),
        captain=captain,
        penalties_fh=halves.count(1),
        penalties_sh=halves.count(2),
    )
