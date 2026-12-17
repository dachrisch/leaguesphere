"""Shared test data for the match report sheets."""

import uuid
from datetime import date, datetime, time

from django.utils import timezone

from gameevents.models import GameEvent
from gameevents.service.vocabulary import PENALTY
from gamedays.models import Gameday, Gameinfo, Person, Team, TeamLog
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameOfficialFactory,
    GameresultFactory,
    GameSetupFactory,
    TeamFactory,
    PersonFactory,
    TeamLogFactory,
    UserFactory,
)

from passcheck.models import PasscheckVerification
from roster.models import SidelinePresence, SidelineRole
from roster.tests.setup_factories.factories_roster import (
    PlayerFactory,
    PlayerlistFactory,
    PlayerlistGamedayFactory,
)


def _team(name: str) -> Team:
    # description is what the report shows; TeamFactory would take a sequence.
    return TeamFactory(name=name, description=name)


def roster_player(
    gameday: Gameday,
    team: Team,
    jersey: int,
    first_name: str,
    last_name: str,
    pass_number: str,
    sex: int | None = Person.MALE,
    year_of_birth: int | None = 1999,
    foreigner_marker: bool = False,
    has_youth_pass: bool = False,
):
    person = PersonFactory(
        first_name=first_name,
        last_name=last_name,
        sex=sex,
        year_of_birth=year_of_birth,
    )
    # the factory's jersey_number (10-89) is not the number worn on the gameday
    return PlayerlistGamedayFactory(
        playerlist=PlayerlistFactory(
            team=team,
            player=PlayerFactory(
                person=person,
                pass_number=pass_number,
                foreigner_marker=foreigner_marker,
                has_youth_pass=has_youth_pass,
            ),
            # roster numbers must be unique per team; only the gameday's counts
            jersey_number=None,
        ),
        gameday=gameday,
        gameday_jersey=jersey,
    )


def add_sideline(
    gameday: Gameday,
    team: Team,
    *,
    role: str = "Physio",
    first_name: str = "Petra",
    last_name: str = "Physio",
    present: bool = True,
):
    """One sideline entry of ``team`` with its gameday presence."""
    role_row, _ = SidelineRole.objects.get_or_create(
        name=role, defaults={"sort_order": 20}
    )
    person = PersonFactory(first_name=first_name, last_name=last_name)
    row = PlayerlistFactory(
        team=team,
        jersey_number=None,
        sideline_role=role_row,
        player=PlayerFactory(person=person, pass_number="424242"),
    )
    SidelinePresence.objects.create(playerlist=row, gameday=gameday, present=present)
    return row


def _add_rosters(gameday: Gameday, home: Team, away: Team) -> None:
    roster_player(gameday, home, 7, "Kim", "Beispiel", "10402", sex=Person.FEMALE)
    roster_player(gameday, home, 3, "Alex", "Muster", "10401")
    roster_player(gameday, away, 9, "Sascha", "Fiktiv", "20409")
    PasscheckVerification.objects.create(
        gameday=gameday,
        team=home,
        user=UserFactory(username="passchecker"),
        official_name="Schmidt",
        note="nachgereicht",
    )


def report_gameday(games: int = 1, with_rosters: bool = False) -> Gameday:
    """A gameday of finished games, each with a result, setup, referee and
    one penalty; optionally with both rosters and a passcheck for home."""
    gameday = GamedayFactory(date=date(2027, 5, 1))
    home = _team("Adler Demo")
    away = _team("Bären Demo")
    officiating = _team("Falken Demo")
    if with_rosters:
        _add_rosters(gameday, home, away)

    for index in range(games):
        gameinfo = GameinfoFactory(
            gameday=gameday,
            scheduled=time(10 + index, 0),
            field=1,
            officials=officiating,
            status=Gameinfo.STATUS_COMPLETED,
            gameStarted=time(11, 2),
            gameFinished=time(11, 41),
        )
        GameresultFactory(gameinfo=gameinfo, team=home, fh=13, sh=7, isHome=True)
        GameresultFactory(gameinfo=gameinfo, team=away, fh=6, sh=6, isHome=False)
        GameSetupFactory(
            gameinfo=gameinfo,
            homeCaptain="Muster",
            awayCaptain="Fiktiv",
            note="Unterbrechung",
        )
        GameOfficialFactory(gameinfo=gameinfo, name="Schmidt", position="Referee")
        TeamLogFactory(
            gameinfo=gameinfo,
            team=away,
            sequence=1,
            player=9,
            event=PENALTY,
            input="Holding",
            half=1,
            created_time=time(11, 20),
        )

    return gameday


def add_placeholder_game(gameday: Gameday) -> Gameinfo:
    """A playoff game not yet played, between two teams without any roster."""
    gameinfo = GameinfoFactory(
        gameday=gameday,
        scheduled=time(18, 0),
        field=1,
        officials=_team("Schiri Demo"),
        status=Gameinfo.STATUS_PUBLISHED,
    )
    for name, is_home in (("Gewinner HF1", True), ("Gewinner HF2", False)):
        GameresultFactory(
            gameinfo=gameinfo, team=_team(name), fh=None, sh=None, isHome=is_home
        )
    return gameinfo


CONDUCT = "Unsportliches Verhalten Defense"
GROSS_CONDUCT = "Grob unsportliches Verhalten Defense"


def add_penalty(game: Gameinfo, name: str, player=None, team: str = "Bären Demo"):
    """One more penalty of ``team``."""
    return TeamLogFactory(
        gameinfo=game,
        team=Team.objects.get(name=team),
        sequence=game.teamlog_set.count() + 1,
        player=player,
        event=PENALTY,
        input=name,
        half=2,
        created_time=time(11, 30),
    )


def add_home_passchecks(gameday: Gameday) -> None:
    """A second, later pass check entry for home, both with fixed local times."""
    first = PasscheckVerification.objects.get(gameday=gameday)
    later = PasscheckVerification.objects.create(
        gameday=gameday,
        team=first.team,
        user=first.user,
        official_name="Nachtrag",
        note=None,
    )
    for entry, hour in ((first, 9), (later, 12)):
        PasscheckVerification.objects.filter(pk=entry.pk).update(
            created_at=timezone.make_aware(datetime(2027, 5, 1, hour, 30))
        )


def add_second_half_penalty(game: Gameinfo) -> None:
    """A second penalty of the away team, in the second half."""
    log = game.teamlog_set.get()
    TeamLogFactory(
        gameinfo=game,
        team=log.team,
        sequence=2,
        player=4,
        event=PENALTY,
        input="Holding",
        half=2,
        created_time=time(11, 35),
    )


def add_conduct_penalty(game: Gameinfo, payload: dict, player=None) -> None:
    """Give the game's penalty the event scorecard v2 writes it from."""
    log = game.teamlog_set.get()
    TeamLog.objects.filter(pk=log.pk).update(player=player)
    GameEvent.objects.create(
        game=game,
        seq=1,
        client_id=uuid.uuid4(),
        type=GameEvent.Type.PENALTY,
        code=log.input,
        side="away",
        source="v2",
        client_at=timezone.now(),
        payload=payload,
        team_log=log,
    )
