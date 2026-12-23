"""Roster's gamedays hooks: the rows the exports and the match report render."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from roster.service import gamedays_hooks as hooks
from roster.tests.setup_factories.factories_roster import PlayerlistGamedayFactory


def _jersey_rows():
    return [
        {
            "gameday_id": 1,
            "gameday_jersey": 7,
            "playerlist__team_id": 2,
            "playerlist__player__person__first_name": "First",
            "playerlist__player__person__last_name": "Last",
        }
    ]


@pytest.mark.django_db
@pytest.mark.query_assertion_exempt("formats mocked rows; no real database read")
def test_player_jersey_names_empty_and_populated():
    with patch("roster.service.gamedays_hooks.PlayerlistGameday.objects") as objects:
        objects.filter.return_value.values.return_value = []
        assert hooks.player_jersey_names(1).empty
        objects.filter.return_value.values.return_value = _jersey_rows()
        frame = hooks.player_jersey_names(1)
        assert frame["first_name"].iloc[0] == "First"
        assert frame["team_id"].iloc[0] == 2


@pytest.mark.django_db
@pytest.mark.query_assertion_exempt("formats mocked rows; no real database read")
def test_season_player_jersey_names():
    with patch("roster.service.gamedays_hooks.PlayerlistGameday.objects") as objects:
        objects.filter.return_value.values.return_value = []
        assert hooks.season_player_jersey_names("S").empty
        objects.filter.return_value.values.return_value = _jersey_rows()
        assert len(hooks.season_player_jersey_names("S")) == 1


def test_jersey_players_reads_the_given_gamedays_only():
    with patch("roster.service.gamedays_hooks.PlayerlistGameday.objects") as objects:
        objects.filter.return_value.values_list.return_value = [(1, 2, 7, 3, "F", "L")]
        assert hooks.jersey_players([1]) == [(1, 2, 7, 3, "F", "L")]
    objects.filter.assert_called_once_with(gameday_id__in=[1])


@pytest.mark.django_db
def test_jersey_players_returns_the_real_roster_rows_of_the_gameday(
    django_assert_num_queries,
):
    participation = PlayerlistGamedayFactory(gameday_jersey=7)
    PlayerlistGamedayFactory()

    with django_assert_num_queries(1):
        rows = hooks.jersey_players([participation.gameday_id])

    player = participation.playerlist.player
    assert rows == [
        (
            participation.gameday_id,
            participation.playerlist.team_id,
            7,
            player.pk,
            player.person.first_name,
            player.person.last_name,
        )
    ]


def test_roster_rows_filters_by_join_and_leave_dates():
    from django.db.models import Q

    with patch("roster.service.gamedays_hooks.PlayerlistGameday.objects") as objects:
        scoped = objects.filter.return_value
        joined = scoped.filter.return_value
        active = joined.filter.return_value
        active.select_related.return_value = ["row"]
        assert hooks.roster_rows(9, [2], "2030-01-01") == ["row"]
    objects.filter.assert_called_once_with(gameday_id=9, playerlist__team_id__in=[2])
    scoped.filter.assert_called_once_with(playerlist__joined_on__lte="2030-01-01")
    joined.filter.assert_called_once_with(
        Q(playerlist__left_on__isnull=True) | Q(playerlist__left_on__gt="2030-01-01")
    )


def test_register_registers_only_the_roster_hooks():
    with patch("roster.service.gamedays_hooks.registry.register") as register:
        hooks.register()
    assert register.call_count == 4
    assert {call.args[0] for call in register.call_args_list} == {
        "player_jersey_names",
        "season_player_jersey_names",
        "jersey_players",
        "roster_rows",
    }
