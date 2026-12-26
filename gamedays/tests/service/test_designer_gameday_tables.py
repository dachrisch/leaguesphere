"""Group and final tables of gamedays published from the Designer (bug 3 of #3423)."""

from datetime import date
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User

from gameday_designer.service.canvas_publish_service import CanvasPublishService
from gameday_designer.tests.test_builtin_template_bracket import (
    GROUP_A,
    GROUP_B,
    _play,
    _six_team_state,
)
from gamedays.models import Gameday, GamedayDesignerState, Gameinfo, League, Season
from gamedays.service.designer_table_rules import (
    is_bracket_game,
    placement_of,
    stage_category,
)
from gamedays.service.model_wrapper import GamedayModelWrapper
from league_table.tests.setup_factories.db_setup_leaguetable import (
    LEAGUE_TABLE_TEST_RULESET,
)
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
)

GROUP_TABLE = [
    (GROUP_A, "A1", 4),
    (GROUP_A, "A2", 2),
    (GROUP_A, "A3", 0),
    (GROUP_B, "B1", 4),
    (GROUP_B, "B2", 2),
    (GROUP_B, "B3", 0),
]


@pytest.fixture
def gameday(db):
    gameday = Gameday.objects.create(
        name="Designer gameday",
        season=Season.objects.create(name="2026"),
        league=League.objects.create(name="League"),
        date=date(2026, 5, 1),
        start="10:00",
        author=User.objects.create_user(username="organizer", password="pw"),
    )
    GamedayDesignerState.objects.create(gameday=gameday, state_data=_six_team_state())
    CanvasPublishService(gameday).apply()
    for standing in (
        *(f"{group} Game {n}" for group in "AB" for n in (1, 2, 3)),
        *("SF1", "SF2", "3rd Place", "Final"),
    ):
        _play(gameday, standing, away_points=14 if standing[0] == "B" else 13)
    return gameday


@pytest.fixture
def ruleset(gameday):
    LeagueSeasonConfigFactory(league=gameday.league, season=gameday.season)
    with patch(
        "league_table.service.datatypes.LeagueConfigRuleset.from_ruleset",
        return_value=LEAGUE_TABLE_TEST_RULESET,
    ):
        yield


def _rows(table):
    return list(
        table[["standing", "team__description", "win_points"]].itertuples(
            index=False, name=None
        )
    )


def test_group_tables_without_a_ruleset(gameday, django_assert_num_queries):
    with django_assert_num_queries(5):
        table = GamedayModelWrapper(gameday.pk).get_qualify_table()

    assert _rows(table) == GROUP_TABLE


@pytest.mark.parametrize("published_category", ["final", "preliminary"])
def test_tables_with_a_ruleset(
    gameday, ruleset, published_category, django_assert_num_queries
):
    # Gamedays generated before the category was kept stored "preliminary".
    Gameinfo.objects.filter(gameday=gameday, stage="Playoffs").update(
        stage_category=published_category
    )

    with django_assert_num_queries(6):
        wrapper = GamedayModelWrapper(gameday.pk)
        group_table = wrapper.get_qualify_table()
        final_table = wrapper.get_final_table()

    assert [(row[0], row[1]) for row in _rows(group_table)] == [
        row[:2] for row in GROUP_TABLE
    ]
    assert list(group_table["rank"]) == [1, 2, 3, 1, 2, 3]
    # A1 beats B1 in the final and B2 beats A2 for third place; the group thirds
    # follow, B3 with the better score first.
    assert list(final_table["team__description"]) == [
        *("A1", "B1", "B2", "A2"),
        *("B3", "A3"),
    ]
    # The bracket keeps resolving by the stored game names.
    assert "SF1" in wrapper.standings()


def test_groups_named_in_the_standing_stay_separate(gameday, django_assert_num_queries):
    """A migrated classic schedule keeps both groups in one stage."""
    for letter in "AB":
        Gameinfo.objects.filter(
            gameday=gameday, standing__startswith=f"{letter} Game"
        ).update(stage="Vorrunde", standing=f"Gruppe {letter}")

    with django_assert_num_queries(5):
        table = GamedayModelWrapper(gameday.pk).get_qualify_table()

    assert [row[:2] for row in _rows(table)] == [
        (stage.replace("Group Stage", "Gruppe"), team) for stage, team, _ in GROUP_TABLE
    ]


@pytest.mark.parametrize(
    "name, placement",
    [
        ("Final", "P1"),
        ("Finale", "P1"),
        ("3rd Place", "P3"),
        ("3. Platz", "P3"),
        ("Spiel um Platz 5", "P5"),
        ("Platz 7", "P7"),
        ("Kleines Finale", "P3"),
        ("5th Place", "P5"),
        ("3rd/5th Final", "P5"),
        ("3rd/5th 3rd Place", "P7"),
        ("SF1", None),
        ("A Game 1", None),
        ("Gruppe 1", None),
    ],
)
def test_placement_of(name, placement):
    assert placement_of(name) == placement


@pytest.mark.parametrize(
    "category, name, expected",
    [
        ("preliminary", "Halbfinale 1", "final"),
        ("preliminary", "3rd/5th SF2", "final"),
        ("preliminary", "5-8 HF2", "final"),
        ("preliminary", "VF1", "final"),
        ("preliminary", "A Game 1", "preliminary"),
        ("placement", "3rd/5th Final", "placement"),
        ("custom", "SF1", "custom"),
    ],
)
def test_stage_category(category, name, expected):
    assert stage_category(category, name) == expected
    assert is_bracket_game("Spiel 1") is False
