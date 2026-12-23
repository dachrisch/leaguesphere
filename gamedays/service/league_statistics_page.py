"""The tables of the statistics page, built from the season's statistics."""

from __future__ import annotations

from dataclasses import dataclass

from django.utils.translation import gettext_lazy as _

from gamedays.service.league_statistics import (
    LeagueStatistics,
    PlayerStat,
    top_players,
)

# Bootstrap classes for columns that only one screen width shows.
WIDE = "d-none d-md-table-cell"
NARROW = "d-md-none"


@dataclass(frozen=True)
class Column:
    label: str
    attr: str
    css: str = ""


@dataclass(frozen=True)
class Cell:
    value: int
    css: str


@dataclass(frozen=True)
class PlayerRow:
    rank: int
    player: PlayerStat
    cells: list[Cell]


@dataclass(frozen=True)
class PlayerTab:
    key: str
    title: str
    columns: list[Column]
    rows: list[PlayerRow]


_TD = _("gamedays.statistics.col_td")
_ONE_XP = _("gamedays.statistics.col_one_xp")
_TWO_XP = _("gamedays.statistics.col_two_xp")

# (key, title, ranked by, columns)
_PLAYER_TABS = (
    (
        "points",
        _("gamedays.statistics.tab_scores"),
        "points",
        [
            Column(_("gamedays.statistics.col_points"), "points"),
            Column(_TD, "touchdowns"),
            Column(_("gamedays.statistics.col_xp"), "extra_points", NARROW),
            Column(_ONE_XP, "one_xp", WIDE),
            Column(_TWO_XP, "two_xp", WIDE),
            Column(_("gamedays.statistics.col_safeties"), "safeties", WIDE),
        ],
    ),
    (
        "touchdowns",
        _("gamedays.statistics.tab_touchdowns"),
        "touchdowns",
        [Column(_TD, "touchdowns")],
    ),
    (
        "extra-points",
        _("gamedays.statistics.tab_extra_points"),
        "extra_points",
        [
            # The sum the tab is ranked by.
            Column(_("gamedays.statistics.col_xp"), "extra_points"),
            Column(_ONE_XP, "one_xp"),
            Column(_TWO_XP, "two_xp"),
        ],
    ),
    (
        "interceptions",
        _("gamedays.statistics.tab_interceptions"),
        "interceptions",
        [Column(_("gamedays.statistics.col_interceptions"), "interceptions")],
    ),
    (
        "safeties",
        _("gamedays.statistics.tab_safeties"),
        "safeties",
        [Column(_("gamedays.statistics.col_safeties"), "safeties")],
    ),
)


def player_tabs(statistics: LeagueStatistics) -> list[PlayerTab]:
    """One table per tab, each ranked by its own value up to the league's top N."""
    return [
        PlayerTab(
            key=key,
            title=title,
            columns=columns,
            rows=[
                PlayerRow(
                    rank,
                    player,
                    [Cell(getattr(player, c.attr), c.css) for c in columns],
                )
                for rank, player in top_players(
                    statistics.players, ranked_by, statistics.top_n
                )
            ],
        )
        for key, title, ranked_by, columns in _PLAYER_TABS
    ]
