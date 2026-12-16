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
    ON,
    OFF,
    SHADOW,
    decide,
    register_policy,
    register_rollout,
    scopes_for,
    register_shadow,
    unregister_policy,
    unregister_shadow,
)
from core.authz import port


class TestPort(SimpleTestCase):
    def setUp(self):
        saved = (port._can, port._scopes_for, port._rollout, port._shadow)
        self.addCleanup(lambda: setattr(port, "_can", saved[0]))
        self.addCleanup(lambda: setattr(port, "_scopes_for", saved[1]))
        self.addCleanup(lambda: setattr(port, "_rollout", saved[2]))
        self.addCleanup(lambda: setattr(port, "_shadow", saved[3]))
        unregister_policy()
        unregister_shadow()

    def test_the_policy_and_the_comparator_are_removed_apart(self):
        def recorder(*args):
            return None

        register_policy(lambda actor, action, obj, league: True, lambda *a: None)
        register_shadow(recorder)
        unregister_policy()
        assert port._shadow is recorder
        register_policy(lambda actor, action, obj, league: True, lambda *a: None)
        unregister_shadow()
        assert port._shadow is None
        assert policy_registered()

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
        assert not re.search(match.group(1), str(REFUSED_DETAIL), re.IGNORECASE)


class TestDecide(SimpleTestCase):
    def setUp(self):
        saved = (port._can, port._scopes_for, port._rollout, port._shadow)
        self.addCleanup(lambda: setattr(port, "_can", saved[0]))
        self.addCleanup(lambda: setattr(port, "_scopes_for", saved[1]))
        self.addCleanup(lambda: setattr(port, "_rollout", saved[2]))
        self.addCleanup(lambda: setattr(port, "_shadow", saved[3]))
        unregister_policy()
        unregister_shadow()
        self.legacy_calls = 0

    def legacy(self, value):
        def thunk():
            self.legacy_calls += 1
            return value

        return thunk

    def setup(self, mode, new):
        register_policy(lambda *a: new, lambda *a: Scopes())
        register_rollout(lambda *a: mode)

    def test_without_a_rollout_lookup_the_mode_is_off(self):
        register_policy(lambda *a: False, lambda *a: Scopes())
        assert decide(Actor(), "x", None, legacy=self.legacy(True)) is True
        assert self.legacy_calls == 1

    def test_off_returns_legacy_and_never_asks_the_kernel(self):
        register_rollout(lambda *a: OFF)  # no policy registered: can() would raise
        assert decide(Actor(), "x", None, legacy=self.legacy(True)) is True
        assert decide(Actor(), "x", None, legacy=self.legacy(False)) is False

    def test_on_returns_the_kernel_and_never_calls_legacy(self):
        self.setup(ON, True)
        assert decide(Actor(), "x", None, legacy=self.legacy(False)) is True
        self.setup(ON, False)
        assert decide(Actor(), "x", None, legacy=self.legacy(True)) is False
        assert self.legacy_calls == 0

    def test_shadow_returns_legacy_and_logs_a_disagreement(self):
        self.setup(SHADOW, True)
        with self.assertLogs("authz.shadow", "WARNING") as logs:
            assert (
                decide(Actor(), "game.score", None, legacy=self.legacy(False)) is False
            )
        assert "kind=widening" in logs.output[0]
        self.setup(SHADOW, False)
        with self.assertLogs("authz.shadow", "WARNING") as logs:
            assert decide(Actor(), "game.score", None, legacy=self.legacy(True)) is True
        assert "kind=narrowing" in logs.output[0]

    def test_shadow_agreement_logs_nothing(self):
        self.setup(SHADOW, True)
        with self.assertNoLogs("authz.shadow", "WARNING"):
            assert decide(Actor(), "x", None, legacy=self.legacy(True)) is True

    def test_arguments_reach_the_rollout_lookup_and_the_kernel(self):
        seen = []
        register_policy(lambda *a: seen.append(("can", a)) or True, lambda *a: Scopes())
        register_rollout(lambda *a: seen.append(("rollout", a)) or ON)
        actor, obj = Actor(), object()
        decide(actor, "x", obj, legacy=self.legacy(False), league=3)
        assert seen == [
            ("rollout", (actor, "x", obj, 3)),
            ("can", (actor, "x", obj, 3)),
        ]

    def test_a_failing_kernel_in_shadow_never_breaks_the_request(self):
        def boom(*a):
            raise RuntimeError("kernel bug")

        register_policy(boom, lambda *a: Scopes())
        register_rollout(lambda *a: SHADOW)
        with self.assertLogs("authz.shadow", "ERROR"):
            assert decide(Actor(), "x", None, legacy=self.legacy(True)) is True

    def test_a_failing_rollout_lookup_fails_open_to_the_legacy_answer(self):
        def broken(*args):
            raise RuntimeError("database gone")

        register_policy(lambda *a: False, lambda *a: Scopes())
        register_rollout(broken)
        with self.assertLogs("authz.shadow", "ERROR") as logs:
            assert decide(Actor(), "x", None, legacy=self.legacy(True)) is True
        assert "rollout lookup failed" in logs.output[0]
        assert self.legacy_calls == 1

    def test_decide_takes_the_league_where_can_does_and_legacy_by_keyword(self):
        register_policy(lambda *a: True, lambda *a: Scopes())
        register_rollout(lambda *a: ON)
        assert decide(Actor(), "x", None, 7, legacy=self.legacy(False)) is True
        with pytest.raises(TypeError):
            decide(Actor(), "x", None, 7)  # no thunk
        with pytest.raises(TypeError):
            decide(Actor(), "x", None, None, self.legacy(True))  # not positional
