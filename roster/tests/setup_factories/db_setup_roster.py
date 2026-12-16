"""DB setup helpers for roster tests (roster's tables).

Mirror of ``passcheck.tests.setup_factories.db_setup_passcheck`` with the roster
models substituted. ``EligibilityRule`` stays passcheck's: it is verification
data, not roster data, and the verification API is what reads it.
"""

from datetime import datetime

from gamedays.models import League, Person, Season, Team
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from passcheck.tests.setup_factories.factories_passcheck import EligibilityRuleFactory
from roster.models import Playerlist, SidelineRole
from roster.tests.setup_factories.factories_roster import (
    PlayerlistFactory,
    PlayerlistTransferFactory,
)

# (name, sort_order) of the rows migration roster.0007 seeds in a real DB. CI
# runs pytest with --nomigrations, so that RunPython never executes there:
# tests that need roles call create_sideline_roles() in their setup instead.
SIDELINE_ROLES = (
    ("Trainer", 10),
    ("Physio", 20),
    ("Mannschaftsarzt", 30),
    ("Betreuer", 40),
    ("Cheerleader", 50),
    ("Social-Media", 60),
    ("Sonstiges", 99),
)


def create_sideline_roles():
    """Seed the SidelineRole rows the data migration creates in real DBs."""
    for name, sort_order in SIDELINE_ROLES:
        SidelineRole.objects.get_or_create(
            name=name, defaults={"sort_order": sort_order}
        )


class DbSetupRoster:
    @staticmethod
    def create_playerlist_for_team(
        team=None, gamedays=()
    ) -> tuple[Team, Playerlist, Playerlist, Playerlist]:
        if team is None:
            team = TeamFactory(name="Roster team")
        if len(gamedays) == 0:
            gamedays = [GamedayFactory(), GamedayFactory()]
        today = datetime.today()
        female = PlayerlistFactory(
            team=team,
            jersey_number=7,
            player__pass_number=7777777,
            player__person__first_name="Fia",
            player__person__last_name="Female",
            player__person__sex=Person.FEMALE,
            player__person__year_of_birth=1982,
            gamedays=[*gamedays],
        )
        young = PlayerlistFactory(
            team=team,
            jersey_number=1,
            player__pass_number=123,
            player__person__first_name="Yonathan",
            player__person__last_name="Young",
            player__person__sex=Person.MALE,
            player__person__year_of_birth=today.year - 18,
            gamedays=[*gamedays],
        )
        old = PlayerlistFactory(
            team=team,
            jersey_number=99,
            player__pass_number=9999999,
            player__person__first_name="Oscar",
            player__person__last_name="Old",
            player__person__sex=Person.MALE,
            player__person__year_of_birth=1900,
            gamedays=[*gamedays],
        )
        return team, female, young, old

    @staticmethod
    def create_playerlist_for_team_with_eligibility_rule() -> (
        tuple[League, Season, Team]
    ):
        prime_league, second_league, third_league, season, team = (
            DbSetupRoster.create_eligibility_rules()
        )
        DBSetup().create_new_user(team.name)
        prime_gameday = GamedayFactory(season=season, league=prime_league)
        third_league_gameday = GamedayFactory(season=season, league=third_league)
        EligibilityRuleFactory(
            league=second_league,
            eligible_in=[prime_league],
            max_gamedays=3,
            is_relegation_allowed=True,
        )
        EligibilityRuleFactory(
            league=second_league,
            eligible_in=[third_league],
            max_gamedays=2,
            max_subs_in_other_leagues=2,
        )
        DbSetupRoster.create_playerlist_for_team(
            team, [prime_gameday, third_league_gameday]
        )
        return prime_league, season, team

    @staticmethod
    def create_eligibility_rules() -> tuple[League, League, League, Season, Team]:
        second_league = LeagueFactory(name="Second League")
        prime_league = LeagueFactory(name="Prime League")
        third_league = LeagueFactory(name="Third League")
        season = SeasonFactory(name="Season 1")
        second_league_team = TeamFactory(name="Second league team")
        SeasonLeagueTeamFactory(
            season=season, league=second_league, teams=[second_league_team]
        )
        EligibilityRuleFactory(
            league=second_league,
            eligible_in=[prime_league],
            max_gamedays=3,
            minimum_player_strength=0,
            is_relegation_allowed=True,
        )
        EligibilityRuleFactory(
            league=second_league,
            eligible_in=[third_league],
            max_gamedays=2,
            minimum_player_strength=0,
            max_subs_in_other_leagues=2,
        )
        return prime_league, second_league, third_league, season, second_league_team

    @staticmethod
    def create_player_transfer(number=1):
        return [PlayerlistTransferFactory() for _ in range(number)]
