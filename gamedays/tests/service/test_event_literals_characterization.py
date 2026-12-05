"""Characterization of the gamedays event names before V3d moves them.

Phase 8, stream V3d (dachrisch/leaguesphere#2730). These modules still spell
event wire names (``TeamLog.event``) by hand. The names are stored data, so
the switch to ``gameevents.service.vocabulary`` must not change one byte: this
module pins every name each spot writes, reads or compares, by its literal
value, before the switch and unchanged after it.
"""

from __future__ import annotations

import pandas as pd
import pytest
from django.test import TestCase
from rest_framework.exceptions import ValidationError

from gamedays.api.write_guards import MAX_CHALLENGE_TEXT, validate_gamelog_payload
from gamedays.models import Gameinfo, TeamLog
from gamedays.service import gameday_settings
from gamedays.service.game_service import GameService
from gamedays.service.gameday_service import GamedayGameService
from gamedays.service.model_helper import TeamLogHelper
from gamedays.tests.setup_factories.db_setup import DBSetup


def test_gameday_settings_keep_the_period_and_clock_wire_names():
    assert gameday_settings.CLOCK == "Spielzeit"
    assert gameday_settings.TIMEOUT == "Auszeit"
    assert gameday_settings.GAME_START == "Spiel gestartet"
    assert gameday_settings.SECOND_HALF_START == "2. Halbzeit gestartet"
    assert gameday_settings.GAME_END == "Spiel beendet"
    # The scoring tiebreak try, not the "Overtime startet" period marker.
    assert gameday_settings.OVERTIME == "Overtime"


def test_teamlog_helper_excludes_the_same_rows_in_the_same_order():
    assert TeamLogHelper.EXCLUDED_EVENTS == [
        "Strafe",
        "Spielzeit",
        "Auszeit",
        "First Down",
    ]


class TestGameServicePeriodRows(TestCase):
    def test_each_transition_writes_its_period_wire_name(self):
        gameday = DBSetup().g62_status_empty()
        game = Gameinfo.objects.first()
        service = GameService(game.pk)

        service.update_gamestart(gameday.author)
        service.update_halftime(gameday.author)
        service.update_game_finished(gameday.author)

        with self.assertNumQueries(1):
            events = list(
                TeamLog.objects.filter(gameinfo=game)
                .order_by("pk")
                .values_list("event", flat=True)
            )
        assert events == [
            "Spiel gestartet",
            "2. Halbzeit gestartet",
            "Spiel beendet",
        ]


def _payload(*entries, half=1):
    return {"event": list(entries), "half": half}


def test_a_challenge_text_up_to_the_limit_passes():
    validate_gamelog_payload(
        _payload({"name": "Challenge", "input": "x" * MAX_CHALLENGE_TEXT})
    )


def test_a_challenge_text_over_the_limit_is_rejected():
    with pytest.raises(ValidationError) as raised:
        validate_gamelog_payload(
            _payload({"name": "Challenge", "input": "x" * (MAX_CHALLENGE_TEXT + 1)})
        )
    assert "challenge text" in str(raised.value.detail["event"])


def test_a_challenge_without_text_passes():
    validate_gamelog_payload(_payload({"name": "Challenge"}))


def test_only_the_challenge_wire_name_is_length_checked():
    # Same long text under another name (and a near-miss spelling) passes.
    long_text = "x" * (MAX_CHALLENGE_TEXT + 1)
    validate_gamelog_payload(_payload({"name": "Strafe", "input": long_text}))
    validate_gamelog_payload(_payload({"name": "challenge", "input": long_text}))


@pytest.mark.parametrize(
    "data, field",
    [
        ({"event": "Touchdown", "half": 1}, "event"),
        ({"event": [], "half": 1}, "event"),
        ({"event": ["Touchdown"], "half": 1}, "event"),
        ({"event": [{"name": ""}], "half": 1}, "event"),
        ({"event": [{"name": "Touchdown"}], "half": 3}, "half"),
    ],
)
def test_malformed_payloads_stay_rejected(data, field):
    with pytest.raises(ValidationError) as raised:
        validate_gamelog_payload(data)
    assert field in raised.value.detail


@pytest.mark.parametrize("name", ["1-Extra-Punkt", "2-Extra-Punkte"])
def test_a_missed_try_keeps_its_strike_through(name):
    row = pd.Series(
        {"event": name, "value": 0, "player": "#3", "input": "nicht verwandelt"}
    )
    assert GamedayGameService._format_event_with_player(row) == (
        f"<s>{name}</s> #3 nicht verwandelt"
    )


def test_a_missed_try_skips_empty_player_and_input():
    row = pd.Series(
        {"event": "2-Extra-Punkte", "value": 0, "player": None, "input": "  "}
    )
    assert GamedayGameService._format_event_with_player(row) == (
        "<s>2-Extra-Punkte</s>"
    )


def test_a_scored_try_is_not_struck_through():
    row = pd.Series({"event": "1-Extra-Punkt", "value": 1, "player": "#3"})
    row["input"] = float("nan")
    assert GamedayGameService._format_event_with_player(row) == "1-Extra-Punkt #3 "


def test_a_timeout_row_shows_the_time():
    row = pd.Series({"event": "Auszeit", "value": 0, "player": "", "input": "1:5"})
    assert GamedayGameService._format_event_with_player(row) == "Auszeit @ 1:05"


def test_another_row_shows_player_and_input():
    row = pd.Series({"event": "Touchdown", "value": 6, "player": "#7", "input": "Lauf"})
    assert GamedayGameService._format_event_with_player(row) == "Touchdown #7 Lauf"
