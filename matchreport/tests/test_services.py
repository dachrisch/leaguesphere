from http import HTTPStatus

from django.urls import reverse

from django.contrib.auth.models import User
from django.test import TestCase

from gamedays.api.game_views import GameFinalizeUpdateView
from gamedays.api.serializers import GameFinalizer
from gamedays.constants import API_GAME_FINALIZE
from gamedays.models import Gameinfo, Team, GameSetup
from gamedays.tests.setup_factories.db_setup import DBSetup
from matchreport.service.matchreport_service import (
    MatchreportService,
    EmptyMatchReportService,
)
from matchreport.service.report_data import load_gameday_report
from passcheck.service.passcheck_service import PasscheckServicePlayers
from roster.tests.setup_factories.db_setup_roster import DbSetupRoster


class TestMatchreportService(TestCase):

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_matchreport_service_no_gameday_found(self):
        with self.assertNumQueries(1):
            service = MatchreportService.create(00)
        self.assertIsInstance(service, EmptyMatchReportService)

    def test_gameday_report_of_a_finalized_gameday(self):
        gameday = DBSetup().g62_with_tiebreak_finished()

        all_games = list(gameday.gameinfo_set.all())

        last_game = all_games[-1]

        for game in all_games:

            final_note = ""

            if game.id == last_game.id:
                final_note = "Disqualifikation von #99 von Team A1"

            game_setup, _ = GameSetup.objects.get_or_create(gameinfo_id=game.id)
            serializer = GameFinalizer(
                instance=game_setup,
                data={
                    "homeCaptain": "Home Captain",
                    "awayCaptain": "Away Captain",
                    "note": final_note,
                    "hasFinalScoreChanged": True,
                },
            )
            self.assertTrue(serializer.is_valid())
            serializer.save()

        DBSetup().create_teamlog_flag(
            gameinfo=last_game,
            team=Team.objects.filter(name="A1").first(),
            player=99,
            half=1,
            input_value="Grob unsportliches Verhalten Offense",
        )

        psp = PasscheckServicePlayers()

        all_teams = Team.objects.exclude(name__in=["teamName", "officials"]).all()

        for team in all_teams:

            DbSetupRoster().create_playerlist_for_team(team=team, gamedays=[gameday])

            roster = [
                {
                    "id": playerlist_entry.id,  # Playerlist PK: roster ids address playerlist rows (see RosterSerializer), not Player rows
                    "first_name": playerlist_entry.player.person.first_name,
                    "last_name": playerlist_entry.player.person.last_name,
                    "jersey_number": 4,
                    "pass_number": playerlist_entry.player.pass_number,
                    "sex": playerlist_entry.player.person.sex,
                    "gamedays_counter": {"6": 3, "7": 0, "8": 0},
                    "key": idx,
                    "isSelected": True,
                }
                for idx, playerlist_entry in enumerate(team.roster_entries.all())
            ]

            psp.create_roster_and_passcheck_verification(
                team_id=team.id,
                gameday_id=gameday.id,
                user=User.objects.first(),
                data={
                    "official_name": "Testbert Official",
                    "roster": roster,
                    "note": "Alles gut!",
                },
            )

        with self.assertNumQueries(11):
            report = load_gameday_report(gameday, rosters=True)

        self.assertEqual(len(report.passchecks), len(all_teams))

        rostered = [team for team in report.teams if team.players]
        self.assertEqual(len(rostered), len(all_teams))
        for team in rostered:
            self.assertEqual(len(team.players), 3)

        self.assertEqual(len(report.games), gameday.gameinfo_set.count())

        for game in report.games:
            self.assertEqual(game.status, Gameinfo.STATUS_COMPLETED)
            self.assertEqual(game.away.captain, "Away Captain")
            self.assertEqual(game.home.captain, "Home Captain")

            if game.gameinfo_id == last_game.id:
                self.assertTrue("Disqualifikation" in game.note)
                self.assertEqual(len(game.penalties), 1)

            else:
                self.assertEqual(game.note, "")
                self.assertEqual(len(game.penalties), 0)

    def test_matchreport_service_passcheck_player_list(self):
        gameday = DBSetup().g62_with_tiebreak_finished()

        all_teams = Team.objects.exclude(name__in=["teamName", "officials"]).all()
        psp = PasscheckServicePlayers()

        for team in all_teams:
            DbSetupRoster().create_playerlist_for_team(team=team, gamedays=[gameday])

            roster = [
                {
                    "id": playerlist_entry.id,  # Playerlist PK: roster ids address playerlist rows (see RosterSerializer), not Player rows
                    "first_name": playerlist_entry.player.person.first_name,
                    "last_name": playerlist_entry.player.person.last_name,
                    "jersey_number": 4,
                    "pass_number": playerlist_entry.player.pass_number,
                    "sex": playerlist_entry.player.person.sex,
                    "gamedays_counter": {"6": 3, "7": 0, "8": 0},
                    "key": idx,
                    "isSelected": True,
                }
                for idx, playerlist_entry in enumerate(team.roster_entries.all())
            ]

            psp.create_roster_and_passcheck_verification(
                team_id=team.id,
                gameday_id=gameday.id,
                user=User.objects.first(),
                data={
                    "official_name": "Testbert Official",
                    "roster": roster,
                    "note": "Alles gut!",
                },
            )

        with self.assertNumQueries(2):
            ms = MatchreportService.create(gameday.pk)
            player_list = ms.get_passcheck_player_list()

        expected_columns = list(
            {
                "Trikotnr.",
                "Spieler Team",
                "Passnummer",
                "Vorname",
                "Nachname",
                "Geburtsdatum",
                "Geschlecht",
            }
        )
        self.assertEqual(set(player_list.columns), set(expected_columns))
        self.assertEqual(len(player_list), 3 * len(all_teams))

    def test_matchreport_service_empty_passcheck_player_list(self):
        with self.assertNumQueries(1):
            service = MatchreportService.create(0)
            player_list = service.get_passcheck_player_list()

        expected_columns = list(
            {
                "Trikotnr.",
                "Spieler Team",
                "Passnummer",
                "Vorname",
                "Nachname",
                "Geburtsdatum",
                "Geschlecht",
            }
        )
        self.assertEqual(set(player_list.columns), set(expected_columns))
        self.assertEqual(len(player_list), 0)
