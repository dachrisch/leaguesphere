from gamedays.models import League, Season, Team
from gamedays.tests.setup_factories.factories import (
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from passcheck.tests.setup_factories.factories_passcheck import EligibilityRuleFactory


class DbSetupPasscheck:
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
