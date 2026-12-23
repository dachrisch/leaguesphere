"""Gamedays-side access points for the roster hooks (Phase 1, #2537).

Split out of ``passcheck_hooks`` in Phase R2: these three hooks read roster rows
and are implemented by ``roster``; the verification hooks stay in
``passcheck_hooks``.
"""

from __future__ import annotations

from gamedays.service.registry import get


def player_jersey_names(gameday_id):
    return get("player_jersey_names")(gameday_id)


def season_player_jersey_names(season_name):
    return get("season_player_jersey_names")(season_name)


def jersey_players(gameday_ids):
    """``(gameday_id, team_id, jersey, player_id, first_name, last_name)`` rows."""
    return get("jersey_players")(gameday_ids)


def roster_rows(gameday_id, team_ids, joined_before):
    return get("roster_rows")(gameday_id, team_ids, joined_before)
