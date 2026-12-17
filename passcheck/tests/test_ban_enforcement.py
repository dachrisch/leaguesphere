"""Phase 5: ban enforcement in the passcheck, through the roster port.

A ban is roster data, so passcheck asks ``core.roster_port.active_bans`` and
never imports ``roster``. The ban message becomes the row's
``validationError`` *before* the eligibility validator runs -- including its
exemption path (youth/female), which would otherwise let the player through.
"""

from datetime import date, timedelta
from unittest.mock import patch

from django.test import TestCase

from core import roster_port
from gamedays.models import Gameday, Person
from gamedays.service.team_permission import UserRequestPermission
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameresultFactory,
    GameinfoFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from passcheck.api.serializers import RosterValidationSerializer
from passcheck.models import TeamRelationship
from passcheck.service.eligibility_validation import EligibilityValidator
from passcheck.service.passcheck_service import PasscheckService
from passcheck.tests.setup_factories.db_setup_passcheck import DbSetupPasscheck
from passcheck.tests.setup_factories.factories_passcheck import EligibilityRuleFactory
from roster.models import PlayerBan
from roster.tests.setup_factories.db_setup_roster import DbSetupRoster

BAN_MESSAGE = (
    "Gesperrt bis 01.02.2030 (§60a). Erster spielberechtigter Spieltag: 10.02.2030."
)


class BanEnforcementFixture(TestCase):
    def setUp(self):
        self.league = LeagueFactory(name="Ban League")
        self.season = SeasonFactory(name="Ban Season")
        self.team = TeamFactory(name="BanTeam", description="BanTeam")
        SeasonLeagueTeamFactory(
            season=self.season, league=self.league, teams=[self.team]
        )
        self.gameday: Gameday = DBSetup().create_empty_gameday()
        self.gameday.league = self.league
        self.gameday.season = self.season
        self.gameday.save(update_fields=["league", "season"])
        home = TeamFactory(name="BanHome", description="BanHome")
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

    def payload(self, team_id=None):
        service = PasscheckService(UserRequestPermission(is_staff=True, is_user=True))
        return service.get_roster_with_validation(
            team_id or self.team.pk, self.gameday.pk
        )

    @staticmethod
    def rows(payload):
        return {row["id"]: row for row in payload["team"]["roster"]}

    def add_related_team(self):
        """A second team of the club, playing in another league."""
        other_league = LeagueFactory(name="Ban Other League")
        other_team = TeamFactory(name="BanOtherTeam", description="BanOtherTeam")
        relationship = TeamRelationship.objects.create(
            team=self.team, league=self.league
        )
        relationship.additional_teams.add(other_team)
        TeamRelationship.objects.create(team=other_team, league=other_league)
        EligibilityRuleFactory(
            league=other_league,
            eligible_in=[self.league],
            max_gamedays=99,
            minimum_player_strength=0,
        )
        _, _, young, _ = DbSetupRoster.create_playerlist_for_team(
            other_team, [self.gameday]
        )
        return other_team, young


class TestBanEnforcement(BanEnforcementFixture):
    def test_a_banned_player_carries_the_ban_message(self):
        with patch.object(
            roster_port,
            "active_bans",
            return_value={self.young.player_id: BAN_MESSAGE},
        ):
            with self.assertNumQueries(8):
                rows = self.rows(self.payload())
        assert rows[self.young.pk]["validationError"] == BAN_MESSAGE
        assert rows[self.young.pk]["isBanned"] is True

    def test_no_ban_keeps_the_row_without_a_validation_error(self):
        with patch.object(roster_port, "active_bans", return_value={}):
            with self.assertNumQueries(8):
                rows = self.rows(self.payload())
        assert "validationError" not in rows[self.young.pk]
        assert "isBanned" not in rows[self.young.pk]
        assert "validationError" not in rows[self.female.pk]

    def test_the_port_is_asked_for_the_roster_players_on_the_gameday_date(self):
        with patch.object(roster_port, "active_bans", return_value={}) as bans:
            self.payload()
        args, _ = bans.call_args
        assert args[0] == self.team.pk
        assert args[1] == self.gameday.date
        assert set(args[2]) == {
            self.female.player_id,
            self.young.player_id,
            self.old.player_id,
        }

    def test_a_banned_additional_team_player_carries_the_ban_message(self):
        _, young = self.add_related_team()
        with patch.object(
            roster_port, "active_bans", return_value={young.player_id: BAN_MESSAGE}
        ):
            payload = self.payload()
        rows = {row["id"]: row for row in payload["additionalTeams"][0]["roster"]}
        assert rows[young.pk]["validationError"] == BAN_MESSAGE
        assert rows[young.pk]["isBanned"] is True

    def test_a_real_ban_blocks_until_its_end_and_then_expires(self):
        today = self.gameday.date
        ban = PlayerBan.objects.create(
            player_id=self.old.player_id,
            ban_type="disciplinary",
            start_date=today - timedelta(days=1),
            end_date=today + timedelta(days=1),
            rule_reference="§147",
            note="Unsportliches Verhalten",
        )
        with self.assertNumQueries(9):
            rows = self.rows(self.payload())
        end = ban.end_date.strftime("%d.%m.%Y")
        assert rows[self.old.pk]["validationError"].startswith(
            f"Gesperrt bis {end} (§147)."
        )
        assert rows[self.old.pk]["isBanned"] is True
        ban.end_date = today - timedelta(days=1)
        ban.save(update_fields=["end_date"])
        with self.assertNumQueries(9):
            rows = self.rows(self.payload())
        assert "validationError" not in rows[self.old.pk]
        assert "isBanned" not in rows[self.old.pk]

    # query-assertion-exempt: asserts the fail-loud port contract, no row read
    def test_an_unwired_port_fails_loud_instead_of_serving_no_bans(self):
        saved_reader = roster_port._reader
        roster_port.unregister_roster_reader()
        self.addCleanup(roster_port.register_roster_reader, saved_reader)
        row = {
            "id": 1,
            "player__id": 2,
            "jersey_number": 1,
            "gameday_jersey": None,
            "player__person__first_name": "A",
            "player__person__last_name": "B",
            "player__pass_number": 1,
            "player__person__sex": Person.MALE,
            "player__person__year_of_birth": 1990,
            "is_selected": False,
            "joined_on": date(2020, 1, 1),
            "left_on": None,
        }
        with patch.object(roster_port, "roster_for_gameday", return_value=[row]):
            with self.assertRaises(roster_port.RosterPortNotRegistered):
                self.payload()

    # query-assertion-exempt: asserts that an empty roster asks no ban query
    def test_an_empty_roster_asks_no_ban_query(self):
        empty_team = TeamFactory(name="EmptyBanTeam", description="EmptyBanTeam")
        with patch.object(roster_port, "active_bans", return_value={}) as bans:
            payload = self.payload(team_id=empty_team.pk)
        bans.assert_not_called()
        assert payload["team"]["roster"] == []


class TestBanBeforeExemption(TestCase):
    """The ban message wins over the validator's exemption path."""

    def setUp(self):
        (
            prime_league,
            second_league,
            _,
            season,
            second_league_team,
        ) = DbSetupPasscheck.create_eligibility_rules()
        self.prime_gameday = GamedayFactory(season=season, league=prime_league)
        self.validator = EligibilityValidator(second_league, self.prime_gameday)
        self.league_id = f"{self.prime_gameday.league_id}"

    def row(self, player_id, year_of_birth, sex):
        return {
            "id": player_id,
            "player__id": player_id,
            "player__person__first_name": "Bana",
            "player__person__last_name": "Nana",
            "jersey_number": 3,
            "player__pass_number": 3,
            "player__foreigner_marker": False,
            "player__has_youth_pass": False,
            "player__person__sex": sex,
            "player__person__year_of_birth": year_of_birth,
            self.league_id: 5,
            "is_selected": False,
            "gameday_jersey": None,
            "left_on": None,
            "joined_on": "2006-09-19",
        }

    def serialize(self, row, bans=None):
        """Serialize one row; the ban decision itself never queries."""
        context = {
            "validator": self.validator,
            "all_leagues": [{"gamedays__league": self.prime_gameday.league_id}],
        }
        if bans is not None:
            context["bans"] = bans
        return dict(
            RosterValidationSerializer(instance=[row], context=context, many=True).data[
                0
            ]
        )

    def test_the_youth_exemption_hides_the_rule_error(self):
        youth = self.row(1, date.today().year - 16, Person.MALE)
        with self.assertNumQueries(0):
            data = self.serialize(youth)
        assert "validationError" not in data

    def test_a_ban_wins_over_the_youth_exemption(self):
        youth = self.row(1, date.today().year - 16, Person.MALE)
        with self.assertNumQueries(0):
            data = self.serialize(youth, bans={1: BAN_MESSAGE})
        assert data["validationError"] == BAN_MESSAGE
        assert data["isBanned"] is True

    def test_a_ban_wins_over_the_women_exemption(self):
        woman = self.row(2, 1990, Person.FEMALE)
        with self.assertNumQueries(0):
            without_ban = self.serialize(woman)
            with_ban = self.serialize(woman, bans={2: BAN_MESSAGE})
        assert "validationError" not in without_ban
        assert with_ban["validationError"] == BAN_MESSAGE

    def test_a_ban_wins_over_the_rule_error_of_a_non_exempt_player(self):
        adult = self.row(3, 1990, Person.MALE)
        with self.assertNumQueries(0):
            rule_error = self.serialize(adult)
            ban_error = self.serialize(adult, bans={3: BAN_MESSAGE})
        assert "validationError" in rule_error
        assert ban_error["validationError"] == BAN_MESSAGE
