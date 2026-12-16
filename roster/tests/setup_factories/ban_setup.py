"""Scenario builder for the Phase 4 ban tests (roster's own rows + passcheck's
club/eligibility data, which tests may use directly)."""

from dataclasses import dataclass, field
from datetime import date, datetime

from django.utils import timezone

from gamedays.models import League, Person, Season, SeasonLeagueTeam, Team
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameresultFactory,
    LeagueFactory,
    PersonFactory,
    SeasonFactory,
    TeamFactory,
)
from league_table.models import LeagueSeasonConfig
from roster.models import Player, Playerlist, PlayerlistTransfer
from roster.tests.setup_factories.factories_roster import (
    PlayerFactory,
    PlayerlistFactory,
    PlayerlistGamedayFactory,
    PlayerlistTransferFactory,
)

REFERENCE = timezone.make_aware(datetime(2030, 1, 1, 12, 0))


@dataclass
class BanScenario:
    season: Season
    league: League
    source_team: Team
    receiving_team: Team
    player: Player
    roster_row: Playerlist
    transfer: PlayerlistTransfer
    gamedays: list = field(default_factory=list)


def create_ban_scenario(
    *,
    receiving_dates=(),
    prior=True,
    prior_date=date(2029, 12, 1),
    age=30,
    sex=Person.MALE,
    config=None,
    season_started=True,
    reference=REFERENCE,
    season_name="2030",
) -> BanScenario:
    """One transfer from a source team to a receiving team in season 2030.

    ``receiving_dates`` are the receiving team's scheduled gamedays (each gets a
    Gameresult for it, so it counts). ``prior`` adds a gameday participation of
    the player before the reference date; ``config`` is a dict of
    ``LeagueSeasonConfig`` ban fields.
    """
    season = SeasonFactory(name=season_name)
    league = LeagueFactory(name="Ban League")
    source_team = TeamFactory(name="Ban Source")
    receiving_team = TeamFactory(name="Ban Receiving")
    slt, _ = SeasonLeagueTeam.objects.get_or_create(season=season, league=league)
    slt.teams.add(source_team, receiving_team)
    person = PersonFactory(
        sex=sex, year_of_birth=reference.year - age, first_name="Ben"
    )
    player = PlayerFactory(person=person, pass_number=123456)
    roster_row = PlayerlistFactory(
        team=source_team, player=player, season=season, jersey_number=None
    )
    if season_started:
        started = GamedayFactory(
            season=season,
            league=league,
            date=prior_date if prior else reference.date(),
        )
        if prior:
            PlayerlistGamedayFactory(playerlist=roster_row, gameday=started)
    transfer = PlayerlistTransferFactory(
        current_team=roster_row, new_team=receiving_team, season=season
    )
    PlayerlistTransfer.objects.filter(pk=transfer.pk).update(
        created_at=reference, team_confirmed_at=reference
    )
    transfer.refresh_from_db()
    gamedays = []
    for day in receiving_dates:
        gameday = GamedayFactory(season=season, league=league, date=day)
        GameresultFactory(gameinfo__gameday=gameday, team=receiving_team)
        gamedays.append(gameday)
    if config is not None:
        LeagueSeasonConfig.objects.create(league=league, season=season, **config)
    return BanScenario(
        season=season,
        league=league,
        source_team=source_team,
        receiving_team=receiving_team,
        player=player,
        roster_row=roster_row,
        transfer=transfer,
        gamedays=gamedays,
    )
