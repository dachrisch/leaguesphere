"""The vocabulary module (Phase 8, V1).

A wire name here is a ``TeamLog.event`` value. These tests prove the constants
are the definition's spelling, byte for byte, so moving a literal cannot change
stored data.
"""

from __future__ import annotations

import pytest

from gameevents.service.rules import load_rules, scoring_values
from gameevents.service.vocabulary import (
    CHALLENGE,
    CLOCK,
    EVENTS,
    FIELD_POSITION,
    FIRST_DOWN,
    GAME_END,
    GAME_START,
    HALF_TIME,
    INTERCEPTION,
    OVERTIME,
    OVERTIME_START,
    PASS,
    PASS_INCOMPLETE,
    PAT1,
    PAT2,
    PENALTY,
    RUN,
    SACK,
    SAFETY_1,
    SAFETY_2,
    TIMEOUT,
    TOUCHDOWN,
    TURNOVER,
    label,
    wire,
)

# The directory's conftest pins the database (user id 1 + foreign keys).
pytestmark = pytest.mark.django_db

EXPECTED_WIRES = {
    "touchdown": "Touchdown",
    "pat1": "1-Extra-Punkt",
    "pat2": "2-Extra-Punkte",
    "overtime": "Overtime",
    "safety1": "Safety (+1)",
    "safety2": "Safety (+2)",
    "turnover": "Turnover",
    "interception": "Interception",
    "first_down": "First Down",
    "penalty": "Strafe",
    "clock": "Spielzeit",
    "timeout": "Auszeit",
    "period_start": "Spiel gestartet",
    "period_half": "2. Halbzeit gestartet",
    "period_overtime": "Overtime startet",
    "period_end": "Spiel beendet",
    "pass": "Pass",
    "pass_incomplete": "Pass unvollständig",
    "run": "Run",
    "sack": "Sack",
    "challenge": "Challenge",
    "field_position": "Feldposition",
}


def test_the_constant_wires_are_the_stored_bytes():
    assert {
        "touchdown": TOUCHDOWN,
        "pat1": PAT1,
        "pat2": PAT2,
        "overtime": OVERTIME,
        "safety1": SAFETY_1,
        "safety2": SAFETY_2,
        "turnover": TURNOVER,
        "interception": INTERCEPTION,
        "first_down": FIRST_DOWN,
        "penalty": PENALTY,
        "clock": CLOCK,
        "timeout": TIMEOUT,
        "period_start": GAME_START,
        "period_half": HALF_TIME,
        "period_overtime": OVERTIME_START,
        "period_end": GAME_END,
        "pass": PASS,
        "pass_incomplete": PASS_INCOMPLETE,
        "run": RUN,
        "sack": SACK,
        "challenge": CHALLENGE,
        "field_position": FIELD_POSITION,
    } == EXPECTED_WIRES


def test_every_code_is_unique_and_the_accessors_read_the_definition():
    assert set(EVENTS) == set(EXPECTED_WIRES)
    assert wire("turnover") == "Turnover"
    assert label("turnover") == "Turnover"
    assert label("period_end") == "Spiel beendet"


def test_scoring_values_accept_an_explicit_definition():
    definition = load_rules()

    assert scoring_values(definition) == scoring_values()
