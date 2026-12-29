"""Swiss standings hook branches (gameday_designer shard, #3491)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from gameday_designer.service import gamedays_hooks as hooks
from gameday_designer.service.swiss_tournament_service import SwissTournamentError


def test_swiss_standings_hook_returns_none_without_config_or_when_standings_fail():
    gameday = SimpleNamespace(pk=1)
    with patch.object(hooks, "SwissTournamentService") as service_cls:
        service_cls.return_value.get_config.return_value = None
        assert hooks.swiss_standings(gameday) is None

        service_cls.return_value.get_config.return_value = {"rounds": 2}
        service_cls.return_value.standings.side_effect = SwissTournamentError("bad")
        assert hooks.swiss_standings(gameday) is None

        service_cls.return_value.standings.side_effect = None
        service_cls.return_value.standings.return_value = [{"team": "SwissT0"}]
        service_cls.return_value.get_config.return_value = {
            "rounds": 2,
            "completedRounds": ["r1"],
        }
        assert hooks.swiss_standings(gameday) == {
            "standings": [{"team": "SwissT0"}],
            "rounds_completed": 1,
            "rounds_total": 2,
        }
