"""Characterization of the event vocabulary before it moves (Phase 8, V1).

The wire names below are persisted in ``TeamLog.event``. They are pinned here
*and* on the V1 PR above, so moving them into the sport definition and the
vocabulary module cannot change a single stored byte.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from gameevents.service import projector
from gameevents.service.legacy import LEGACY_EVENTS
from gameevents.service.rules import load_rules, scoring_values
from gamedays.service import gamelog
from liveticker.api.serializers import EVENT_TYPE_BY_NAME

# The directory's conftest pins the database (user id 1 + foreign keys), so
# even a data-only module needs the marker.
pytestmark = pytest.mark.django_db

WIRE_NAMES = {
    "Touchdown",
    "1-Extra-Punkt",
    "2-Extra-Punkte",
    "Overtime",
    "Safety (+1)",
    "Safety (+2)",
    "Turnover",
    "Interception",
    "First Down",
    "Strafe",
    "Spielzeit",
    "Auszeit",
    "Spiel gestartet",
    "2. Halbzeit gestartet",
    "Overtime startet",
    "Spiel beendet",
    "Pass",
    "Pass unvollständig",
    "Run",
    "Sack",
    "Challenge",
    "Feldposition",
}

SCORING_WIRES = {
    "Touchdown": 6,
    "1-Extra-Punkt": 1,
    "2-Extra-Punkte": 2,
    "Overtime": 1,
    "Safety (+1)": 1,
    "Safety (+2)": 2,
}


def test_scoring_values_are_the_definition():
    assert scoring_values() == SCORING_WIRES


def test_the_definition_keeps_the_scoring_values():
    scoring = load_rules()["scoring"]
    assert scoring["touchdown"] == 6
    assert scoring["try"] == {"5": 1, "10": 2}
    assert scoring["try_safety"] == 1
    assert scoring["safety"] == 2
    assert load_rules()["overtime"]["tiebreak_try"]["points"] == 1


def test_the_legacy_table_speaks_the_same_wire_names():
    assert set(LEGACY_EVENTS) == {
        "Touchdown",
        "1-Extra-Punkt",
        "2-Extra-Punkte",
        "Overtime",
        "Safety (+1)",
        "Safety (+2)",
        "Turnover",
        "Interception",
        "First Down",
        "Strafe",
        "Spielzeit",
        "Auszeit",
        "Spiel gestartet",
        "2. Halbzeit gestartet",
        "Spiel beendet",
    }
    assert set(LEGACY_EVENTS) <= WIRE_NAMES


def test_the_gamelog_scoring_table_and_exclusions_are_pinned():
    assert gamelog.SCORING_EVENT_VALUES == SCORING_WIRES
    assert sorted(gamelog.EXCLUDED_EVENTS) == [
        "Auszeit",
        "First Down",
        "Spielzeit",
        "Strafe",
    ]


def test_the_projector_mirrors_the_gamelog_tables():
    assert projector.SCORING_EVENT_VALUES == gamelog.SCORING_EVENT_VALUES
    assert sorted(projector.EXCLUDED_EVENTS) == sorted(gamelog.EXCLUDED_EVENTS)


def test_the_liveticker_type_table_is_pinned():
    assert {
        name: EVENT_TYPE_BY_NAME[name]
        for name in (
            "Touchdown",
            "1-Extra-Punkt",
            "2-Extra-Punkte",
            "Overtime",
            "Safety (+1)",
            "Safety (+2)",
            "Turnover",
            "Interception",
            "First Down",
            "Strafe",
            "Spielzeit",
            "Auszeit",
            "Spiel gestartet",
            "2. Halbzeit gestartet",
            "Spiel beendet",
            "Pass",
            "Pass unvollständig",
            "Run",
            "Sack",
            "Challenge",
            "Feldposition",
        )
    } == {
        "Touchdown": "touchdown",
        "1-Extra-Punkt": "extra_point",
        "2-Extra-Punkte": "extra_point",
        "Overtime": "overtime_score",
        "Safety (+1)": "safety",
        "Safety (+2)": "safety",
        "Turnover": "turnover",
        "Interception": "interception",
        "First Down": "first_down",
        "Strafe": "penalty",
        "Spielzeit": "clock",
        "Auszeit": "timeout",
        "Spiel gestartet": "period_start",
        "2. Halbzeit gestartet": "period_half",
        "Spiel beendet": "period_end",
        "Pass": "pass",
        "Pass unvollständig": "pass_incomplete",
        "Run": "run",
        "Sack": "sack",
        "Challenge": "challenge",
        "Feldposition": "field_position",
    }


def _entry(event, *, player=7, sequence=1, cop=False, is_deleted=False):
    return SimpleNamespace(
        event=event,
        player=player,
        sequence=sequence,
        cop=cop,
        isDeleted=is_deleted,
    )


@pytest.mark.parametrize(
    ("event", "key"),
    [
        ("Touchdown", "td"),
        ("1-Extra-Punkt", "pat1"),
        ("2-Extra-Punkte", "pat2"),
        ("Overtime", "OT"),
        ("Pass", "Pass"),
    ],
)
def test_gamelog_scoring_entry_keys_are_pinned(event, key):
    rows = gamelog.GameLog.create_entries_for_half(None, [_entry(event)])

    assert rows == [{"sequence": 1, key: 7}]


def test_gamelog_cop_entries_keep_the_event_name():
    rows = gamelog.GameLog.create_entries_for_half(None, [_entry("Turnover", cop=True)])

    assert rows == [{"sequence": 1, "cop": True, "name": "Turnover"}]
