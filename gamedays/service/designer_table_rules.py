"""How the gameday tables read games published from the Gameday Designer.

Classic schedules store the group ("Gruppe 1") or the placement ("P1") in a
game's ``standing``. The Designer stores the game's name there ("A Game 1",
"SF1", "Final") because the bracket resolves winners and losers by it. These
rules derive what the tables need without touching the stored values.
"""

import re

import pandas as pd

from gamedays.service.gameday_settings import (
    GAMEINFO_ID,
    STAGE,
    STAGE_CATEGORY,
    STANDING,
)
from gamedays.service.stage_category import StageCategory

_BRACKET_GAME = re.compile(
    r"(?:.* )?(?:qf|sf|co|vf|hf|viertelfinale|halbfinale) ?\d+", re.IGNORECASE
)
_PLACE = re.compile(
    r"(?:(\d+)(?:st|nd|rd|th|\.) (?:place|platz)|(?:spiel um )?platz (\d+))",
    re.IGNORECASE,
)
_NAMED_PLACEMENTS = {
    "final": "P1",
    "finale": "P1",
    "kleines finale": "P3",
    # the placement round of the built-in 8-team template: the quarterfinal
    # losers play for places 5 to 8
    "3rd/5th final": "P5",
    "3rd/5th 3rd place": "P7",
}


def placement_of(name: str) -> str | None:
    """The classic placement code of a game name: "Final" -> "P1"."""
    name = name.strip()
    if named := _NAMED_PLACEMENTS.get(name.casefold()):
        return named
    if place := _PLACE.fullmatch(name):
        return f"P{place[1] or place[2]}"
    return None


def is_bracket_game(name: str) -> bool:
    return placement_of(name) is not None or bool(_BRACKET_GAME.fullmatch(name.strip()))


def stage_category(category: str, standing: str) -> str:
    """Playoff games of older gamedays were published as preliminary, because the
    generator dropped the category; their names still tell them apart."""
    if category == StageCategory.PRELIMINARY and is_bracket_game(standing):
        return StageCategory.FINAL
    return category


def table_standings(games: pd.DataFrame) -> pd.Series:
    """The ``standing`` the tables group the given Designer games by.

    A game that decides a place gets the classic placement code. Any other game
    belongs to its stage, unless the stage names its groups in ``standing``, as
    gamedays migrated from a classic schedule do: then every value covers
    several games.
    """
    per_game = games.drop_duplicates(GAMEINFO_ID)
    games_per_standing = per_game.groupby([STAGE, STANDING]).size()
    fewest_games = games_per_standing.groupby(STAGE).min()

    def group_of(game):
        if game[STAGE_CATEGORY] != StageCategory.PRELIMINARY:
            return placement_of(game[STANDING]) or game[STANDING]
        if fewest_games[game[STAGE]] > 1:
            return game[STANDING]
        return game[STAGE]

    return games.apply(group_of, axis=1)
