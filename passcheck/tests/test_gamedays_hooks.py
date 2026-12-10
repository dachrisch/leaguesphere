"""Tests for passcheck's gamedays hooks (Phase 1, #2537)."""

from __future__ import annotations

from unittest.mock import patch

import pandas as pd
import pytest

from passcheck.service import gamedays_hooks as hooks


def _unused_jersey_rows():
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
def test_staff_passcheck_details_empty_and_populated():
    with patch(
        "passcheck.service.gamedays_hooks.PasscheckVerification.objects"
    ) as objects:
        objects.filter.return_value.values.return_value = []
        assert list(hooks.staff_passcheck_details(1).columns) == [
            "Zeitpunkt",
            "Schiedsrichter",
            "Account",
            "Team",
            "Notiz",
        ]
        objects.filter.return_value.values.return_value = [
            {
                "created_at": pd.Timestamp("2026-01-01"),
                "official_name": "A",
                "user__username": "u",
                "team__description": "T",
                "note": "a\nb",
            }
        ]
        assert "</br>" in hooks.staff_passcheck_details(1)["Notiz"].iloc[0]


def test_register_registers_all_hooks():
    with patch("passcheck.service.gamedays_hooks.registry.register") as register:
        hooks.register()
    assert register.call_count == 3


def test_annotate_passcheck_uses_result_ids():
    from unittest.mock import patch

    games = [
        {
            "id": 1,
            "id_home": "10",
            "id_away": "11",
        }
    ]
    with (
        patch("passcheck.service.gamedays_hooks.Gameresult.objects") as results,
        patch(
            "passcheck.service.gamedays_hooks.PasscheckVerification.objects"
        ) as verifications,
    ):
        results.filter.return_value.values_list.return_value = [(10, 2), (11, 3)]
        verifications.filter.return_value.values_list.return_value = [2, 3]
        hooks.annotate_passcheck(games, 9)
        assert games[0]["passcheck"] is True


def test_verified_team_ids_with_and_without_a_filter():
    with patch(
        "passcheck.service.gamedays_hooks.PasscheckVerification.objects"
    ) as verifications:
        verifications.filter.return_value.values_list.return_value = [2, 3]
        verifications.filter.return_value.filter.return_value.values_list.return_value = [
            2
        ]
        assert hooks.verified_team_ids(9) == {2, 3}
        assert hooks.verified_team_ids(9, [2]) == {2}
    verifications.filter.assert_called_with(gameday_id=9)
    verifications.filter.return_value.filter.assert_called_once_with(team_id__in=[2])
