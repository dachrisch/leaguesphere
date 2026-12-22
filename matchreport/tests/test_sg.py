"""Spielgemeinschaft (SG) borrowed players on the match report sheets (#3243)."""

from django.test import TestCase

from gamedays.models import Gameinfo
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    TeamFactory,
)
from matchreport.service.report_data import load_gameday_report
from matchreport.tests.report_fixtures import roster_player
from passcheck.models import TeamRelationship


class TestSGBorrowedPlayers(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.app_gameday = GamedayFactory()
        cls.club_a = ClubFactory(name="Report SG Club A")
        cls.club_b = ClubFactory(name="Report SG Club B")
        cls.sg = TeamFactory(name="Report SG", description="Report SG", is_sg=True)
        cls.sg.sg_clubs.add(cls.club_a, cls.club_b)
        cls.member_a = TeamFactory(
            name="Report Member A",
            description="Report Member A",
            club=cls.club_a,
        )
        cls.member_b = TeamFactory(
            name="Report Member B",
            description="Report Member B",
            club=cls.club_b,
        )
        cls.opponent = TeamFactory(
            name="Report Opponent", description="Report Opponent"
        )
        cls.gameday = GamedayFactory()
        cls.game = GameinfoFactory(
            gameday=cls.gameday,
            officials=cls.opponent,
            status=Gameinfo.STATUS_COMPLETED,
        )
        GameresultFactory(gameinfo=cls.game, team=cls.sg, isHome=True, fh=7, sh=0)
        GameresultFactory(
            gameinfo=cls.game, team=cls.opponent, isHome=False, fh=0, sh=0
        )
        relationship = TeamRelationship.objects.create(
            team=cls.sg, league=cls.gameday.league
        )
        relationship.additional_teams.add(cls.member_a, cls.member_b)
        relationship.lower_teams.add(cls.member_a)
        roster_player(
            cls.gameday,
            cls.member_a,
            5,
            "Leih",
            "Loewe",
            "30401",
            foreigner_marker=True,
        )
        roster_player(cls.gameday, cls.member_b, 8, "Zweit", "Zebra", "30402")

    def test_sg_borrowed_players_are_listed_under_the_sg_with_lent_from_and_2(self):
        with self.assertNumQueries(13):
            report = load_gameday_report(self.gameday, rosters=True)

        players = report.players_of(self.sg.pk)
        assert [(p.jersey, p.lent_from, p.markers) for p in players] == [
            (5, "Report Member A", "A2"),
            (8, "Report Member B", ""),
        ]
        assert [team.name for team in report.teams] == ["Report Opponent", "Report SG"]
