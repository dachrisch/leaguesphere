"""Gamedays-side access points for passcheck hooks (Phase 1, #2537).

Phase R2 moved the three roster-data hooks (``player_jersey_names``,
``season_player_jersey_names``, ``roster_rows``) to
:mod:`gamedays.service.roster_hooks`; what is left here is about passcheck's own
verification records.
"""

from __future__ import annotations

from gamedays.service.registry import get


def staff_passcheck_details(gameday_id):
    return get("staff_passcheck_details")(gameday_id)


def annotate_passcheck(games, gameday_id):
    return get("annotate_passcheck")(games, gameday_id)


def verified_team_ids(gameday_id, team_ids=None):
    """``team_ids=None`` asks for every verified team in the gameday."""
    return get("verified_team_ids")(gameday_id, team_ids)
