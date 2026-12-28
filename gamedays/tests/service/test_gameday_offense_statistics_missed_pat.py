"""Gameday offense statistics count only converted extra points (#3492)."""

import datetime

from django.contrib.auth.models import User
from django.test import TestCase

from gameevents.service.vocabulary import PAT1, PAT2, TOUCHDOWN
from gamedays.models import Gameday, Gameinfo, Gameresult, League, Season, Team, TeamLog
from gamedays.service.model_wrapper import GamedayModelWrapper


class TestGamedayOffenseStatisticsMissedPat(TestCase):
    # query-assertion-exempt: statistics regression; query shape is covered by model-wrapper tests
    def test_missed_extra_points_are_not_counted_as_made(self):
        season = Season.objects.create(name="2026")
        league = League.objects.create(name="Stats League")
        author = User.objects.create_user(username="stats-author", password="x")
        gameday = Gameday.objects.create(
            author=author,
            name="Stats Day",
            season=season,
            league=league,
            date=datetime.date(2026, 5, 1),
            start=datetime.time(10, 0),
            format="6_2",
        )
        team = Team.objects.create(name="Alpha", description="Alpha", location="City")
        officials = Team.objects.create(
            name="Officials", description="Officials", location="City"
        )
        game = Gameinfo.objects.create(
            gameday=gameday,
            scheduled=datetime.time(10, 0),
            field=1,
            officials=officials,
            stage="Vorrunde",
            standing="Spiel 1",
        )
        Gameresult.objects.create(gameinfo=game, team=team, isHome=True, fh=12, sh=0)
        Gameresult.objects.create(
            gameinfo=game, team=officials, isHome=False, fh=0, sh=0
        )
        for _ in range(2):
            TeamLog.objects.create(
                gameinfo=game,
                team=team,
                player=7,
                event=TOUCHDOWN,
                sequence=1,
                value=6,
                half=1,
            )
        TeamLog.objects.create(
            gameinfo=game,
            team=team,
            player=7,
            event=PAT1,
            sequence=2,
            value=0,
            half=1,
        )
        TeamLog.objects.create(
            gameinfo=game,
            team=team,
            player=9,
            event=PAT2,
            sequence=3,
            value=2,
            half=1,
        )
        TeamLog.objects.create(
            gameinfo=game,
            team=team,
            player=9,
            event=TOUCHDOWN,
            sequence=4,
            value=6,
            half=1,
        )

        table = GamedayModelWrapper(gameday.pk).get_offense_player_statistics_table()

        by_player = {row["Spieler"]: row for row in table.to_dict(orient="records")}
        missed_only = by_player["Alpha #7"]
        assert missed_only[TOUCHDOWN] == 2
        assert missed_only[PAT1] == 0
        assert missed_only["Punkte"] == 12
        converted = by_player["Alpha #9"]
        assert converted[TOUCHDOWN] == 1
        assert converted[PAT2] == 1
        assert converted["Punkte"] == 8
