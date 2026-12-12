"""Shared test data for the match report sheets."""

from datetime import date, time

from gameevents.service.vocabulary import PENALTY
from gamedays.models import Gameday, Gameinfo, Team
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameOfficialFactory,
    GameresultFactory,
    GameSetupFactory,
    TeamFactory,
    TeamLogFactory,
)


def _team(name: str) -> Team:
    # description is what the report shows; TeamFactory would take a sequence.
    return TeamFactory(name=name, description=name)


def report_gameday(games: int = 1) -> Gameday:
    """A gameday of finished games, each with a result, setup, referee and
    one penalty."""
    gameday = GamedayFactory(date=date(2027, 5, 1))
    home = _team("Adler Demo")
    away = _team("Bären Demo")
    officiating = _team("Falken Demo")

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
