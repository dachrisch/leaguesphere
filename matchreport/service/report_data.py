"""Read model of a gameday for the match report pages and print views.

One query per table, whatever the number of games; the rows are grouped here.
"""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time

from django.db.models import Q
from django.utils.translation import gettext as _

from gameevents.models import GameEvent
from gameevents.service.rules import penalty_rows
from gameevents.service.vocabulary import PENALTY
from gamedays.models import (
    Gameday,
    Gameinfo,
    GameOfficial,
    Gameresult,
    GameSetup,
    Person,
    Team,
    TeamLog,
    TeamNameHistory,
)
from gamedays.service.team_name_history import (
    team_name_as_of_rows,
    team_short_name_as_of_rows,
)
from matchreport.constants import POSITION_ORDER
from matchreport.service.licenses import annotate_licenses, expired_on
from officials.service.officials_compliance_service import (
    GamedayComplianceStatus,
    compute_gameday_officials_compliance,
)
from officials.service.official_profile import official_profile_gamelist_url

from passcheck.models import PasscheckVerification, TeamRelationship
from roster.models import PlayerlistGameday, SidelinePresence


@dataclass
class PlayerRow:
    jersey: int
    name: str
    pass_number: str
    year_of_birth: int | None
    sex: str
    markers: str = ""
    lender_team_id: int | None = None
    lent_from: str = ""


@dataclass
class SidelineRow:
    role: str
    name: str
    pass_number: str = ""


@dataclass
class OfficialRow:
    game_official_id: int
    official_id: int | None
    position: str
    team: str
    name: str
    license: str
    license_expired_on: date | None
    profile_url: str


@dataclass
class PenaltyRow:
    half: int
    time: time
    team: str
    jersey: str
    penalty: str


@dataclass
class Ejection:
    team: str
    jersey: str
    reason: str


def _jersey_numbers(text: str) -> list[int]:
    """The jersey numbers (0 to 99) named in free text, each once, as the field
    app reads them. The text is unbounded, so only short matches are converted."""
    digits = (match.lstrip("0") or "0" for match in re.findall(r"[0-9]+", text))
    return list(dict.fromkeys(int(number) for number in digits if len(number) <= 2))


def _ejections(penalties: list[PenaltyRow]) -> list[Ejection]:
    """Players sent off (BSO § 126): by the penalty itself, or by the second
    unsportsmanlike conduct call against their number in this game."""
    catalogue = penalty_rows()
    ejecting = {row["name"] for row in catalogue if row.get("disqualification")}
    conduct = {row["name"] for row in catalogue if row.get("short") == "UNV"}

    ejections = []
    calls = Counter()
    for penalty in penalties:
        if penalty.penalty in ejecting:
            ejections.append(Ejection(penalty.team, penalty.jersey, penalty.penalty))
        elif penalty.penalty in conduct and penalty.team:
            # one call may name several players, each counted once
            for number in _jersey_numbers(penalty.jersey):
                calls[penalty.team, number] += 1
                if calls[penalty.team, number] == 2:
                    ejections.append(
                        Ejection(
                            penalty.team,
                            str(number),
                            _("matchreport.ejections.second_unsportsmanlike"),
                        )
                    )
    return ejections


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

    @property
    def penalties_total(self) -> int:
        return self.penalties_fh + self.penalties_sh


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

    @property
    def ejections(self) -> list[Ejection]:
        return _ejections(self.penalties)

    @property
    def is_completed(self) -> bool:
        """Only a completed game shows its score and times."""
        return self.status == Gameinfo.STATUS_COMPLETED

    @property
    def status_label(self) -> str:
        # the only stored status that is not German
        return (
            _("matchreport.status.draft")
            if self.status == Gameinfo.STATUS_DRAFT
            else self.status
        )

    @property
    def has_begun(self) -> bool:
        # not gameStarted: a half-time result starts a game without setting it
        return self.status not in (Gameinfo.STATUS_DRAFT, Gameinfo.STATUS_PUBLISHED)


@dataclass
class TeamSummary:
    team_id: int
    name: str
    players: list[PlayerRow]
    sideline: list[SidelineRow] = field(default_factory=list)


@dataclass
class PasscheckRow:
    created_at: datetime
    official_name: str
    account: str
    team_id: int
    team: str
    note: str


@dataclass
class OfficialSummary:
    official_id: int | None
    name: str
    license: str
    license_expired_on: date | None
    profile_url: str
    games: list[int]  # gameinfo ids, in schedule order


@dataclass
class GamedayReport:
    gameday: Gameday
    games: list[GameReport]
    compliance: GamedayComplianceStatus
    rosters_visible: bool
    teams: list[TeamSummary]
    passchecks: list[PasscheckRow]
    officials: list[OfficialSummary]

    @property
    def has_any_roster(self) -> bool:
        return any(team.players for team in self.teams)

    @property
    def teams_missing_passcheck(self) -> set[int]:
        """Teams to warn about: without a roster although they have played and
        others were checked. A playoff placeholder never plays."""
        if not self.has_any_roster:
            return set()
        played = {
            side.team_id
            for game in self.games
            if game.has_begun
            for side in (game.home, game.away)
            if side.team_id
        }
        return played - {team.team_id for team in self.teams if team.players}

    @property
    def penalty_totals(self) -> list[tuple[str, int]]:
        totals = defaultdict(int)
        for game in self.games:
            for side in (game.home, game.away):
                if side.team_id:
                    totals[side.name] += side.penalties_fh + side.penalties_sh
        return sorted(totals.items())

    def players_of(self, team_id: int | None) -> list[PlayerRow]:
        return next((t.players for t in self.teams if t.team_id == team_id), [])

    def sideline_of(self, team_id: int | None) -> list[SidelineRow]:
        return next((t.sideline for t in self.teams if t.team_id == team_id), [])

    def passchecks_of(self, team_id: int | None) -> list[PasscheckRow]:
        return [p for p in self.passchecks if p.team_id == team_id]

    def game(self, gameinfo_id: int) -> GameReport | None:
        return next((g for g in self.games if g.gameinfo_id == gameinfo_id), None)


def _name_histories(gameday: Gameday) -> dict[int, list]:
    """Former names of every team referenced by the gameday, one query.

    One subquery per relation: a single filter over all of them joins the six
    tables and multiplies results, log entries, rosters and crews.
    """
    referenced = Q()
    for relation in (
        "gameresult__gameinfo__gameday",
        "gameinfo__gameday",
        "teamlog__gameinfo__gameday",
        "passcheckverification__gameday",
        "roster_entries__roster_participations__gameday",
        "official__gameofficial__gameinfo__gameday",
    ):
        teams = Team.objects.filter(**{relation: gameday}).values("pk")
        referenced |= Q(team__in=teams)
    grouped: dict[int, list] = {}
    for row in TeamNameHistory.objects.filter(referenced).order_by(
        "team_id", "valid_until", "pk"
    ):
        grouped.setdefault(row.team_id, []).append(row)
    return grouped


def _team_name(team, on_date=None, histories=None) -> str:
    if not team:
        return ""
    if histories is None:
        return team.description
    return team_name_as_of_rows(team.description, histories.get(team.pk, []), on_date)


def load_gameday_report(
    gameday: Gameday, *, rosters: bool, names: bool = False
) -> GamedayReport:
    """``rosters`` and ``names`` are the reader's permissions: player data, and
    the own name of a linked official who was entered without one."""
    on_date = gameday.date
    histories = _name_histories(gameday)
    gameinfos = Gameinfo.objects.filter(gameday=gameday).select_related("officials")
    results = _results_by_side(gameday)
    setups = _setups(gameday)
    officials = _officials(gameday, names, on_date, histories)
    penalties = _penalties(gameday)
    numbers = _conduct_numbers(gameday)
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
                officiating_team=_team_name(gameinfo.officials, on_date, histories),
                home=_team_side(
                    results.get((gameinfo.pk, True)),
                    setup.homeCaptain if setup else "",
                    game_penalties,
                    on_date,
                    histories,
                ),
                away=_team_side(
                    results.get((gameinfo.pk, False)),
                    setup.awayCaptain if setup else "",
                    game_penalties,
                    on_date,
                    histories,
                ),
                note=(setup.note or "") if setup else "",
                officials=officials.get(gameinfo.pk, []),
                penalties=[
                    _penalty_row(log, numbers, on_date, histories)
                    for log in game_penalties
                ],
                violations=compliance.game_violations.get(gameinfo.pk, []),
            )
        )

    playing = _playing_teams(games)
    # a permission gate: without it no player data is queried at all
    team_names, players = (
        _rosters(gameday, playing, on_date, histories) if rosters else ({}, {})
    )
    sideline = _sideline(gameday) if rosters else {}

    return GamedayReport(
        gameday=gameday,
        games=games,
        compliance=compliance,
        rosters_visible=rosters,
        teams=_team_summaries(playing, team_names, players, sideline),
        passchecks=_passchecks(gameday, on_date, histories) if rosters else [],
        officials=_officials_summary(games),
    )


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


def _officials(gameday: Gameday, names: bool, on_date, histories) -> dict:
    game_officials = annotate_licenses(
        GameOfficial.objects.filter(gameinfo__gameday=gameday).select_related(
            "official__team"
        ),
        gameday.date,
    ).order_by("pk")

    rows = defaultdict(list)
    for game_official in game_officials:
        rows[game_official.gameinfo_id].append(
            _official_row(game_official, gameday.date.year, names, on_date, histories)
        )
    for game_rows in rows.values():
        # stable: equal positions keep their pk order
        game_rows.sort(
            key=lambda row: POSITION_ORDER.get(row.position, len(POSITION_ORDER))
        )
    return rows


def _profile_url(official_id: int | None, season: int) -> str:
    # a name-only entry has no profile
    if official_id is None:
        return ""
    return official_profile_gamelist_url(official_id, season)


def _official_name(game_official, names: bool) -> str:
    if game_official.name:
        return game_official.name
    official = game_official.official
    if names and official:
        return f"{official.first_name} {official.last_name}"
    return ""


def _official_row(
    game_official, season: int, names: bool, on_date, histories
) -> OfficialRow:
    official = game_official.official
    license_name = game_official.latest_license
    return OfficialRow(
        game_official_id=game_official.pk,
        official_id=game_official.official_id,
        position=game_official.position,
        team=_team_name(official.team, on_date, histories) if official else "",
        name=_official_name(game_official, names),
        license=license_name or "",
        license_expired_on=(
            None
            if license_name
            else expired_on(game_official.last_started_license_date)
        ),
        profile_url=_profile_url(game_official.official_id, season),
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


def _conduct_numbers(gameday: Gameday) -> dict[int, str]:
    """The numbers of unsportsmanlike conduct calls by ``TeamLog`` pk.

    Scorecard v2 takes them as free text and sends no player, so only the event
    has them.
    """
    payloads = GameEvent.objects.filter(
        game__gameday=gameday,
        type=GameEvent.Type.PENALTY,
        team_log__isnull=False,
    ).values_list("team_log_id", "payload")
    numbers = {}
    for log_id, payload in payloads:
        text = payload.get("unsportsmanlike")
        if isinstance(text, str) and text.strip():
            numbers[log_id] = text.strip()
    return numbers


def _jersey(log: TeamLog, numbers: dict[int, str]) -> str:
    if log.player is not None:
        return str(log.player)
    return numbers.get(log.pk, "")


def _penalty_row(
    log: TeamLog, numbers: dict[int, str], on_date, histories
) -> PenaltyRow:
    return PenaltyRow(
        half=log.half,
        time=log.created_time,
        team=_team_name(log.team, on_date, histories),
        jersey=_jersey(log, numbers),
        penalty=log.input or "",
    )


def _team_side(result, captain: str, penalties: list, on_date, histories) -> TeamSide:
    team_id = result.team_id if result else None
    fh = result.fh if result else None
    sh = result.sh if result else None
    # a penalty without a team belongs to neither side
    halves = [log.half for log in penalties if team_id and log.team_id == team_id]
    return TeamSide(
        team_id=team_id,
        name=_team_name(result.team, on_date, histories) if result else "",
        fh=fh,
        sh=sh,
        total=None if fh is None and sh is None else (fh or 0) + (sh or 0),
        captain=captain,
        penalties_fh=halves.count(1),
        penalties_sh=halves.count(2),
    )


def _playing_teams(games: list[GameReport]) -> dict[int, str]:
    return {
        side.team_id: side.name
        for game in games
        for side in (game.home, game.away)
        if side.team_id
    }


def _rosters(gameday: Gameday, playing: dict, on_date, histories) -> tuple[dict, dict]:
    """Team names and players by team id, borrowed players moved to the teams
    that borrowed them."""
    names = {}
    players = defaultdict(list)
    for entry in (
        PlayerlistGameday.objects.filter(gameday=gameday)
        .select_related("playerlist__team", "playerlist__player__person")
        .order_by("gameday_jersey", "pk")
    ):
        team = entry.playerlist.team
        names[team.pk] = _team_name(team, on_date, histories)
        players[team.pk].append(_player_row(entry))
    _move_borrowed_players(players, names, playing)
    return names, players


def _sideline(gameday: Gameday) -> dict:
    """Checked sideline entries per team on this gameday (present=True only)."""
    rows = defaultdict(list)
    for presence in (
        SidelinePresence.objects.filter(
            gameday=gameday, present=True, playerlist__sideline_role__isnull=False
        )
        .select_related(
            "playerlist__team",
            "playerlist__sideline_role",
            "playerlist__player__person",
        )
        .order_by("playerlist__sideline_role__sort_order", "pk")
    ):
        player = presence.playerlist.player
        person = player.person
        rows[presence.playerlist.team_id].append(
            SidelineRow(
                role=presence.playerlist.sideline_role.name,
                name=f"{person.last_name}, {person.first_name}",
                pass_number=player.pass_number,
            )
        )
    return rows


def _player_row(entry: PlayerlistGameday) -> PlayerRow:
    player = entry.playerlist.player
    person = player.person
    return PlayerRow(
        jersey=entry.gameday_jersey,
        name=f"{person.last_name}, {person.first_name}",
        pass_number=player.pass_number,
        year_of_birth=person.year_of_birth,
        sex=dict(Person.SEX_CHOICES).get(person.sex, ""),
        markers=_base_markers(player),
    )


def _base_markers(player) -> str:
    markers = ""
    if getattr(player, "foreigner_marker", False):
        markers += "A"
    if getattr(player, "has_youth_pass", False):
        markers += "J"
    return markers


def _with_lower_marker(markers: str, is_lower: bool) -> str:
    if not is_lower:
        return markers
    return f"{markers}2"


def _move_borrowed_players(players: dict, names: dict, playing: dict) -> None:
    """The passcheck saves a lent player under the lending team, without a
    record of the borrower, so the partner relationships decide."""
    borrowers, lower_pairs = _relationships(playing)
    for lender_id in list(players):
        if lender_id in playing or lender_id not in borrowers:
            continue
        base_lent = players.pop(lender_id)
        for borrower_id in borrowers[lender_id]:
            lent = [
                replace(
                    p,
                    lent_from=names[lender_id],
                    lender_team_id=lender_id,
                    markers=_with_lower_marker(
                        p.markers, (borrower_id, lender_id) in lower_pairs
                    ),
                )
                for p in base_lent
            ]
            players[borrower_id] = sorted(
                players[borrower_id] + lent, key=lambda p: p.jersey
            )


def _relationships(playing: dict) -> tuple[dict, set]:
    """Playing teams' borrow edges and their explicit lower-team pairs.

    One query joins both M2Ms; the sets collapse the cartesian rows. The
    lower-team marker is only data: a relationship without the explicit
    designation produces no "2".
    """
    borrowers = defaultdict(set)
    lower_pairs = set()
    for borrower_id, lender_id, lower_id in TeamRelationship.objects.filter(
        team_id__in=playing
    ).values_list("team_id", "additional_teams__id", "lower_teams__id"):
        if lender_id is not None:
            borrowers[lender_id].add(borrower_id)
        if lower_id is not None:
            lower_pairs.add((borrower_id, lower_id))
    return borrowers, lower_pairs


def _team_summaries(
    playing: dict, names: dict, players: dict, sideline: dict | None = None
) -> list[TeamSummary]:
    sideline = sideline or {}
    all_names = {**names, **playing}
    teams = [
        TeamSummary(
            team_id=team_id,
            name=all_names[team_id],
            players=players.get(team_id, []),
            sideline=sideline.get(team_id, []),
        )
        for team_id in playing.keys() | players.keys()
    ]
    return sorted(teams, key=lambda team: team.name)


def _passchecks(gameday: Gameday, on_date, histories) -> list[PasscheckRow]:
    return [
        PasscheckRow(
            created_at=passcheck.created_at,
            official_name=passcheck.official_name,
            account=passcheck.user.username if passcheck.user else "",
            team_id=passcheck.team_id,
            team=team_short_name_as_of_rows(
                passcheck.team.name,
                histories.get(passcheck.team_id, []),
                on_date,
            ),
            note=passcheck.note or "",
        )
        for passcheck in PasscheckVerification.objects.filter(gameday=gameday)
        .select_related("user", "team")
        .order_by("created_at", "pk")
    ]


def _officials_summary(games: list[GameReport]) -> list[OfficialSummary]:
    summaries = {}
    for game in games:
        for row in game.officials:
            # an id is an int and a name a str, so the two never collide
            key = row.official_id or row.name
            if not key:
                continue
            summary = summaries.setdefault(
                key,
                OfficialSummary(
                    official_id=row.official_id,
                    name=row.name,
                    license=row.license,
                    license_expired_on=row.license_expired_on,
                    profile_url=row.profile_url,
                    games=[],
                ),
            )
            summary.name = summary.name or row.name
            if game.gameinfo_id not in summary.games:
                summary.games.append(game.gameinfo_id)
    return sorted(summaries.values(), key=lambda summary: summary.name)
