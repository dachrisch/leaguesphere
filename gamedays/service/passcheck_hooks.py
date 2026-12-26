"""Gamedays-side access points for passcheck hooks (Phase 1, #2537).

Phase R2 moved the roster-data hooks to :mod:`gamedays.service.roster_hooks`;
what is left here is about passcheck's own verification records.
"""

from __future__ import annotations

from gamedays.service.registry import get


def staff_passcheck_details(gameday_id):
    return get("staff_passcheck_details")(gameday_id)


def annotate_passcheck(games, gameday_id):
    return get("annotate_passcheck")(games, gameday_id)


def eligibility_rule_gaps(request, leagues):
    """``{league id: setup url}`` for leagues the pass check would refuse."""
    return get("eligibility_rule_gaps")(request, leagues)


def verified_team_ids(gameday_id, team_ids=None):
    """``team_ids=None`` asks for every verified team in the gameday."""
    return get("verified_team_ids")(gameday_id, team_ids)
