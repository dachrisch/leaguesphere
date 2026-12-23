"""Roster implementations of the ``gamedays`` hooks.

Registered from ``RosterConfig.ready()``. These read the roster tables, which
``roster`` owns from Phase R2 on: the gameday exports and the match report show
the roster the management UI writes. Passcheck keeps the hooks about its own
verification records.
"""

from __future__ import annotations

import pandas as pd
from django.db.models import Q

from gamedays.service import registry
from roster.models import PlayerlistGameday

JERSEY_KEY_MAPPING = {
    "gameday_id": "gameday_id",
    "gameday_jersey": "gameday_jersey",
    "playerlist__team_id": "team_id",
    "playerlist__player__person__first_name": "first_name",
    "playerlist__player__person__last_name": "last_name",
}

JERSEY_TYPES = {
    "gameday_id": int,
    "gameday_jersey": int,
    "team_id": int,
    "first_name": str,
    "last_name": str,
}


def _jersey_frame(queryset):
    frame = pd.DataFrame(queryset.values(*JERSEY_KEY_MAPPING))
    if frame.empty:
        return frame
    return frame.rename(columns=JERSEY_KEY_MAPPING).astype(JERSEY_TYPES)


def player_jersey_names(gameday_id):
    return _jersey_frame(PlayerlistGameday.objects.filter(gameday_id=gameday_id))


def season_player_jersey_names(season_name):
    return _jersey_frame(
        PlayerlistGameday.objects.filter(gameday__season__name=season_name)
    )


def jersey_players(gameday_ids):
    return list(
        PlayerlistGameday.objects.filter(gameday_id__in=gameday_ids).values_list(
            "gameday_id",
            "playerlist__team_id",
            "gameday_jersey",
            "playerlist__player_id",
            "playerlist__player__person__first_name",
            "playerlist__player__person__last_name",
        )
    )


def roster_rows(gameday_id, team_ids, joined_before):
    return list(
        PlayerlistGameday.objects.filter(
            gameday_id=gameday_id,
            playerlist__team_id__in=team_ids,
        )
        .filter(playerlist__joined_on__lte=joined_before)
        .filter(
            Q(playerlist__left_on__isnull=True)
            | Q(playerlist__left_on__gt=joined_before)
        )
        .select_related("playerlist__player__person")
    )


def register():
    for name, implementation in (
        ("player_jersey_names", player_jersey_names),
        ("season_player_jersey_names", season_player_jersey_names),
        ("jersey_players", jersey_players),
        ("roster_rows", roster_rows),
    ):
        registry.register(name, implementation, "roster")
