"""The write-audit hook (D5, R3-2): ``audit_write`` and ``write_audit_applies``."""

from django.test import SimpleTestCase

from core.authz import Actor, audit_write, register_write_audit, write_audit_applies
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
