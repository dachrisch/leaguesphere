"""The event vocabulary: the one place code spells a ``TeamLog.event`` value.

Wire names are **stored data** (``TeamLog.event``). A value such as
``"Touchdown"`` may never change, or the history stops matching. The spelling
lives in the sport definition (``gameevents/sport/flag_football_5v5.json``);
this module exposes it as constants so a producer, projector or serializer
cannot quietly type a different string.

``code`` is the stable, language-free identifier new code switches on;
``wire`` is the persisted row name; ``label`` is the display text.
"""

from __future__ import annotations

from dataclasses import dataclass

from gameevents.service.rules import load_rules


@dataclass(frozen=True)
class SportEvent:
    """One entry of the definition's ``events`` list."""

    code: str
    wire: str
    label: str


def _events_by_code() -> dict[str, SportEvent]:
    return {row["code"]: SportEvent(**row) for row in load_rules()["events"]}


#: code -> its wire name and label.
EVENTS: dict[str, SportEvent] = _events_by_code()


def wire(code: str) -> str:
    """The persisted ``TeamLog.event`` name of a stable code."""
    return EVENTS[code].wire


def label(code: str) -> str:
    """The display label of a stable code."""
    return EVENTS[code].label


TOUCHDOWN = wire("touchdown")
PAT1 = wire("pat1")
PAT2 = wire("pat2")
OVERTIME = wire("overtime")
SAFETY_1 = wire("safety1")
SAFETY_2 = wire("safety2")
TURNOVER = wire("turnover")
INTERCEPTION = wire("interception")
FIRST_DOWN = wire("first_down")
PENALTY = wire("penalty")
CLOCK = wire("clock")
TIMEOUT = wire("timeout")
GAME_START = wire("period_start")
HALF_TIME = wire("period_half")
OVERTIME_START = wire("period_overtime")
GAME_END = wire("period_end")
PASS = wire("pass")
PASS_INCOMPLETE = wire("pass_incomplete")
RUN = wire("run")
SACK = wire("sack")
CHALLENGE = wire("challenge")
FIELD_POSITION = wire("field_position")
