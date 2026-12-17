"""Spielberichtsbogen markers A/J and the season-config A-player limit.

Passcheck exposes both markers on every roster row and reports the configured
limit on the team validator so the React app can block selecting more A players
than the league allows (default 3, configurable in ``LeagueSeasonConfig``).
"""

from datetime import date, timedelta

from django.test import TestCase, override_settings

from gamedays.models import Gameday
from gamedays.service.team_permission import UserRequestPermission
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    GameinfoFactory,
    GameresultFactory,
    LeagueFactory,
    SeasonFactory,
    TeamFactory,
)
from league_table.models import LeagueSeasonConfig
from passcheck.models import TeamRelationship
from passcheck.service.passcheck_service import PasscheckException, PasscheckService
from passcheck.tests.setup_factories.factories_passcheck import EligibilityRuleFactory
from roster.models import Player
from roster.tests.setup_factories.db_setup_roster import DbSetupRoster


class MarkerLimitFixture(TestCase):
    def setUp(self):
        self.league = LeagueFactory(name="Marker Limit League")
        self.season = SeasonFactory(name="Marker Limit Season")
        self.team = TeamFactory(name="MarkerLimitTeam", description="MarkerLimitTeam")
        self.gameday: Gameday = DBSetup().create_empty_gameday()
        self.gameday.league = self.league
        self.gameday.season = self.season
        self.gameday.save(update_fields=["league", "season"])
        home = TeamFactory(name="MarkerLimitHome", description="MarkerLimitHome")
        game = GameinfoFactory(gameday=self.gameday, officials=self.team)
        GameresultFactory(gameinfo=game, team=home, isHome=True)
        EligibilityRuleFactory(
            league=self.league,
            eligible_in=[self.league],
            max_gamedays=99,
            minimum_player_strength=0,
        )
        _, self.female, self.young, self.old = DbSetupRoster.create_playerlist_for_team(
            self.team, [self.gameday]
        )
        Player.objects.filter(pk=self.young.player_id).update(
            foreigner_marker=True, has_youth_pass=True
        )

    def payload(self):
        return PasscheckService(
            UserRequestPermission(is_staff=True, is_user=True)
        ).get_roster_with_validation(self.team.pk, self.gameday.pk)


class TestMarkerLimitAndFlags(MarkerLimitFixture):
    # query-assertion-exempt: asserts the default limit and row markers, not a budget
    def test_default_limit_is_three_and_rows_carry_a_and_j(self):
        payload = self.payload()
        assert payload["team"]["validator"]["max_foreigner_marker_players"] == 3
        rows = {row["id"]: row for row in payload["team"]["roster"]}
        assert rows[self.young.pk]["foreigner_marker"] is True
        assert rows[self.young.pk]["has_youth_pass"] is True
        assert rows[self.female.pk]["foreigner_marker"] is False
        assert rows[self.female.pk]["has_youth_pass"] is False

    # query-assertion-exempt: asserts the configured value, not a budget
    def test_configured_limit_overrides_the_default(self):
        LeagueSeasonConfig.objects.create(
            league=self.league,
            season=self.season,
            max_foreigner_marker_players=5,
        )
        payload = self.payload()
        assert payload["team"]["validator"]["max_foreigner_marker_players"] == 5

    # query-assertion-exempt: asserts the configured limit of another season is not used
    def test_another_seasons_config_does_not_change_this_gameday(self):
        other_season = SeasonFactory(name="Marker Limit Other Season")
        LeagueSeasonConfig.objects.create(
            league=self.league,
            season=other_season,
            max_foreigner_marker_players=7,
        )
        payload = self.payload()
        assert payload["team"]["validator"]["max_foreigner_marker_players"] == 3

    # query-assertion-exempt: asserts the non-staff date-rule branch, not a budget
    @override_settings(DEBUG=False)
    def test_non_staff_may_read_a_gameday_dated_today(self):
        self.gameday.date = date.today()
        self.gameday.save(update_fields=["date"])
        payload = PasscheckService(
            UserRequestPermission(is_staff=False, is_user=True)
        ).get_roster_with_validation(self.team.pk, self.gameday.pk)
        assert payload["team"]["name"] == "MarkerLimitTeam"

    # query-assertion-exempt: asserts the non-staff date-rule refusal, not a budget
    @override_settings(DEBUG=False)
    def test_non_staff_is_refused_for_another_date(self):
        self.gameday.date = date.today() + timedelta(days=1)
        self.gameday.save(update_fields=["date"])
        with self.assertRaises(PasscheckException):
            PasscheckService(
                UserRequestPermission(is_staff=False, is_user=True)
            ).get_roster_with_validation(self.team.pk, self.gameday.pk)

    # query-assertion-exempt: asserts the related-team skip branches, not a budget
    def test_same_league_and_empty_related_teams_are_skipped(self):
        same_league = TeamFactory(
            name="SameLeaguePartner", description="SameLeaguePartner"
        )
        TeamRelationship.objects.create(team=same_league, league=self.league)
        empty_league = LeagueFactory(name="Empty Partner League")
        empty_partner = TeamFactory(name="EmptyPartner", description="EmptyPartner")
        TeamRelationship.objects.create(team=empty_partner, league=empty_league)
        relationship = TeamRelationship.objects.create(
            team=self.team, league=self.league
        )
        relationship.additional_teams.add(same_league, empty_partner)

        payload = self.payload()

        assert payload["additionalTeams"] == []
