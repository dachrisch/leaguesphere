"""The port additions of R3-2: the write audit (D5), ``mode_for`` and ``shadow_compare``."""

from django.test import SimpleTestCase

from core.authz import (
    OFF,
    SHADOW,
    Actor,
    audit_write,
    mode_for,
    register_shadow,
    register_write_audit,
    shadow_compare,
    write_audit_applies,
)
from core.authz import port


class TestWriteAuditHook(SimpleTestCase):
    def setUp(self):
        saved = (port._write_audit, port._write_audit_applies)
        self.addCleanup(register_write_audit, *saved)
        register_write_audit(None)

    def test_without_a_recorder_nothing_happens(self):
        audit_write(Actor(), "gameday.edit", object())
        assert write_audit_applies(Actor(), "gameday.edit") is False

    def test_the_recorder_gets_every_argument(self):
        calls = []
        register_write_audit(lambda *args: calls.append(args))
        actor, obj = Actor(), object()
        audit_write(actor, "gameday.edit", obj, 7)
        assert calls == [(actor, "gameday.edit", obj, 7)]

    def test_without_a_check_every_write_applies(self):
        register_write_audit(lambda *args: None)
        assert write_audit_applies(Actor(), "gameday.edit") is True

    def test_the_check_decides_and_gets_every_argument(self):
        asked = []

        def applies(*args):
            asked.append(args)
            return 0

        register_write_audit(lambda *args: None, applies)
        actor = Actor()
        assert write_audit_applies(actor, "gameday.create", None, 3) is False
        assert asked == [(actor, "gameday.create", None, 3)]

    def test_a_failing_recorder_is_not_swallowed(self):
        def boom(*args):
            raise RuntimeError("no audit")

        register_write_audit(boom)
        with self.assertRaises(RuntimeError):
            audit_write(Actor(), "gameday.edit")


class TestModeFor(SimpleTestCase):
    def setUp(self):
        saved = port._rollout
        self.addCleanup(setattr, port, "_rollout", saved)

    def test_without_a_lookup_it_is_off(self):
        port._rollout = None
        assert mode_for(Actor(), "gameday.edit") == OFF

    def test_the_lookup_gets_every_argument(self):
        asked = []
        port._rollout = lambda *args: asked.append(args) or SHADOW
        actor, obj = Actor(), object()
        assert mode_for(actor, "gameday.edit", obj, 3) == SHADOW
        assert asked == [(actor, "gameday.edit", obj, 3)]

    def test_a_failing_lookup_is_off_and_logged(self):
        def boom(*args):
            raise RuntimeError("rows unreadable")

        port._rollout = boom
        with self.assertLogs("authz.shadow", "ERROR"):
            assert mode_for(Actor(), "gameday.edit") == OFF


class TestShadowCompare(SimpleTestCase):
    def setUp(self):
        saved = port._shadow
        self.addCleanup(setattr, port, "_shadow", saved)

    def test_it_reaches_the_recorder_with_every_argument(self):
        calls = []
        register_shadow(lambda *args: calls.append(args))
        actor, obj = Actor(), object()
        shadow_compare(actor, "gameday.edit", obj, 4, True, False)
        assert calls == [(actor, "gameday.edit", obj, 4, True, False)]

    def test_a_failing_recorder_is_logged_not_raised(self):
        def boom(*args):
            raise RuntimeError("recorder down")

        register_shadow(boom)
        with self.assertLogs("authz.shadow", "ERROR"):
            shadow_compare(Actor(), "gameday.edit", None, None, True, False)

    def test_without_a_recorder_a_disagreement_is_logged(self):
        register_shadow(None)
        with self.assertLogs("authz.shadow", "WARNING") as logs:
            shadow_compare(Actor(), "gameday.edit", None, None, False, True)
        assert "kind=widening" in logs.output[0]
        with self.assertNoLogs("authz.shadow", "WARNING"):
            shadow_compare(Actor(), "gameday.edit", None, None, True, True)
