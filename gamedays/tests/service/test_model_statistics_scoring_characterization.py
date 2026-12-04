"""Unit characterization of the scoring-column backfill (Phase 8, V1).

``get_top_scoring_players`` backfills a scoring column that the aggregated
frame does not carry. The league fixtures always carry all five columns, so
this test builds the missing-column case directly; it is what the branch gate
needs after the wire-name literals became vocabulary constants.
"""

from __future__ import annotations

import pandas as pd

from gameevents.service.vocabulary import PAT1, PAT2, SAFETY_1, SAFETY_2, TOUCHDOWN
from gamedays.service.model_statistics_wrapper import LeagueStatisticsModelWrapper


def test_missing_scoring_columns_are_backfilled():
    wrapper = LeagueStatisticsModelWrapper.__new__(LeagueStatisticsModelWrapper)
    wrapper.scoring_column_values = {
        TOUCHDOWN: 6,
        PAT1: 1,
        PAT2: 2,
        SAFETY_1: 1,
        SAFETY_2: 2,
    }
    wrapper.player_aggregation = pd.DataFrame(
        {TOUCHDOWN: [1]}, index=pd.Index(["Wall #7"], name="team_player")
    )

    table = wrapper.get_top_scoring_players(3)

    assert table["Punkte"].tolist() == [6]
    assert set(wrapper.scoring_column_values) <= set(wrapper.player_aggregation.columns)
