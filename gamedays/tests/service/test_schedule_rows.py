"""The schedule rows of the gameday page: plain data, no markup."""

import datetime

import pandas as pd
from django.test import SimpleTestCase, TestCase
from django.utils import translation

from gamedays.models import Team
from gamedays.service.gameday_service import (
    EmptyGamedayService,
    EmptySchedule,
    GamedayService,
)
from gamedays.service.schedule_rows import schedule_rows
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import TeamFactory


def _schedule(**overrides):
    return pd.DataFrame(
        [
            {
                "id": 7,
                "scheduled": datetime.time(9, 5),
                "field": 2,
                "home": "Home",
                "points_home": 12,
                "points_away": 0,
                "away": "Away",
                "officials__name": "Refs",
                "standing": "HF",
                "stage": "Finalrunde",
                "status": "beendet",
                "gameinfo": 7,
                **overrides,
            }
        ]
    )


class TestScheduleRows(SimpleTestCase):
    def test_a_finished_game(self):
        with translation.override("de"):
            [row] = schedule_rows(_schedule())
        assert row == {
            "id": 7,
            "start": datetime.time(9, 5),
            "field": 2,
            "home": "Home",
            "away": "Away",
            "points_home": 12,
            "points_away": 0,
            "officials": "Refs",
            "round": "Finalrunde · HF",
            "status": "beendet",
            "badge": "secondary",
            "has_started": True,
        }

    def test_missing_values_are_none_and_never_nan(self):
        [row] = schedule_rows(
            _schedule(
                home=None,
                away=float("nan"),
                points_home=pd.NA,
                points_away=float("nan"),
                officials__name=None,
                standing="",
            )
        )
        for key in ("home", "away", "points_home", "points_away", "officials"):
            assert row[key] is None, key
        assert row["round"] == "Finalrunde"

    def test_the_badge_follows_the_stored_status(self):
        expected = {
            "DRAFT": ("Entwurf", "primary"),
            "Geplant": ("Geplant", "primary"),
            "Gestartet": ("Gestartet", "warning"),
            "1. Halbzeit": ("1. Halbzeit", "warning"),
            "beendet": ("beendet", "secondary"),
            "": ("", "primary"),
        }
        with translation.override("de"):
            for status, (label, badge) in expected.items():
                [row] = schedule_rows(_schedule(status=status))
                assert (row["status"], row["badge"]) == (label, badge)
                assert row["has_started"] is (badge != "primary")

    def test_a_schedule_without_games_has_no_rows(self):
        assert EmptyGamedayService().get_schedule_rows() == []
        # it used to be the text "None", which counted as a schedule
        assert EmptySchedule().to_html() is None
        assert EmptySchedule().to_json() == "[]"


class TestScheduleRowsOfAGameday(TestCase):
    def test_rows_come_in_playing_order_without_another_query(self):
        gameday = DBSetup().g62_qualify_finished()
        gs = GamedayService.create(gameday.pk)
        with self.assertNumQueries(0):
            rows = gs.get_schedule_rows()
        assert len(rows) == gameday.gameinfo_set.count()
        order = [(row["start"], row["field"]) for row in rows]
        assert order == sorted(order)

    def test_officials_have_the_name_their_own_games_show(self):
        gameday = DBSetup().g62_qualify_finished()
        game, other = gameday.gameinfo_set.order_by("pk")[:2]
        team = other.gameresult_set.get(isHome=True).team
        Team.objects.filter(pk=team.pk).update(
            name="Phoenix United", description="The rising bird team"
        )
        placeholder = TeamFactory(
            name="P2 Gruppe 1", description="dummy XLVII", location="dummy"
        )
        gameday.gameinfo_set.update(officials=placeholder)
        gameday.gameinfo_set.filter(pk=game.pk).update(officials=team)

        gs = GamedayService.create(gameday.pk)
        with self.assertNumQueries(0):
            rows = {row["id"]: row for row in gs.get_schedule_rows()}

        assert rows[game.pk]["officials"] == "The rising bird team"
        assert rows[other.pk]["home"] == "The rising bird team"
        assert rows[other.pk]["officials"] == "P2 Gruppe 1"
        # the JSON payload keeps its short name
        assert "Phoenix United" in set(gs.get_schedule_data()["officials__name"])
