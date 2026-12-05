"""Characterization of the match report's penalty table before V3d.

Phase 8, stream V3d (dachrisch/leaguesphere#2730). The flags table reads the
penalty rows by their stored wire name (``TeamLog.event == "Strafe"``) and
heads the penalty text column "Strafe". Pinned here, by value, so the switch
to the vocabulary keeps both the rows it selects and the column it renders.
"""

from __future__ import annotations

from django.test import TestCase

from gamedays.models import TeamLog
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    TeamFactory,
    UserFactory,
)
from matchreport.service.model_wrapper import MachtreportModelWrapper

COLUMNS = ["Team", "Trikotnr.", "Zeipunkt", "Strafe"]


class TestPenaltyTable(TestCase):
    def setUp(self):
        self.gameday = GamedayFactory()
        self.gameinfo = GameinfoFactory(gameday=self.gameday)
        self.team = TeamFactory(name="Home", description="Home Team")
        self.author = UserFactory()

    def _log(self, sequence, event, **fields):
        TeamLog.objects.create(
            gameinfo=self.gameinfo,
            team=self.team,
            sequence=sequence,
            event=event,
            value=0,
            half=1,
            author=self.author,
            **fields,
        )

    def test_only_penalty_rows_are_listed_under_the_strafe_column(self):
        self._log(0, "Strafe", player=7, input="Holding")
        self._log(1, "Touchdown", player=9)
        self._log(0, "Strafe", player=4, input="Offside", isDeleted=True)
        wrapper = MachtreportModelWrapper(self.gameday.pk)

        with self.assertNumQueries(1):
            table = wrapper._get_game_teamlogs(self.gameinfo.pk)

        assert list(table.columns) == COLUMNS
        assert table[["Team", "Trikotnr.", "Strafe"]].values.tolist() == [
            ["Home Team", 7, "Holding"]
        ]

    def test_no_penalty_gives_an_empty_table_with_the_same_columns(self):
        self._log(1, "Touchdown", player=9)
        wrapper = MachtreportModelWrapper(self.gameday.pk)

        with self.assertNumQueries(1):
            table = wrapper._get_game_teamlogs(self.gameinfo.pk)

        assert table.empty
        assert list(table.columns) == COLUMNS
