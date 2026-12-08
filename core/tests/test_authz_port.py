import re
from pathlib import Path

import pytest
from django.test import SimpleTestCase

from core.authz import (
    REFUSED_DETAIL,
    Actor,
    PolicyNotRegistered,
    Scopes,
    can,
    policy_registered,
    register_policy,
    scopes_for,
    unregister_policy,
)
from core.authz import port


class TestPort(SimpleTestCase):
    def setUp(self):
        saved = (port._can, port._scopes_for)
        self.addCleanup(lambda: setattr(port, "_can", saved[0]))
        self.addCleanup(lambda: setattr(port, "_scopes_for", saved[1]))
        unregister_policy()

    def test_can_without_policy_raises(self):
        assert not policy_registered()
        with pytest.raises(PolicyNotRegistered):
            can(Actor(), "gameday.edit")

    def test_scopes_for_without_policy_raises(self):
        with pytest.raises(PolicyNotRegistered):
            scopes_for(Actor(), "gameday.edit")

    def test_registered_policy_is_called_with_all_arguments(self):
        calls = []
        register_policy(
            lambda actor, action, obj, league: calls.append(
                (actor, action, obj, league)
            )
            or True,
            lambda actor, action: Scopes(league_ids=frozenset({1})),
        )
        actor, obj = Actor(official_id=1), object()
        assert can(actor, "game.score", obj, 4) is True
        assert calls == [(actor, "game.score", obj, 4)]
        assert scopes_for(actor, "game.score") == Scopes(league_ids=frozenset({1}))
        assert policy_registered()

    def test_defaults_obj_and_league_to_none(self):
        seen = []
        register_policy(lambda *a: seen.append(a) or False, lambda *a: Scopes())
        assert can(Actor(), "x") is False
        assert seen[0][2:] == (None, None)

    def test_last_registration_wins(self):
        register_policy(lambda *a: True, lambda *a: Scopes())
        register_policy(lambda *a: False, lambda *a: Scopes())
        assert can(Actor(), "x") is False


class TestRefusedDetail(SimpleTestCase):
    def test_detail_never_matches_scorecard_session_pattern(self):
        ts = (
            Path(__file__).resolve().parents[2]
            / "scorecard_v2/src/offline/sync/conflict.ts"
        ).read_text(encoding="utf-8")
        match = re.search(r"SESSION_DETAIL =\s*/(.+)/i;", ts)
        assert match, "SESSION_DETAIL not found in conflict.ts"
        assert not re.search(match.group(1), REFUSED_DETAIL, re.IGNORECASE)
