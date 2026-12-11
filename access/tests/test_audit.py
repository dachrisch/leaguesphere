"""The write audit (D5, R3-2): a SYSTEM_ADMIN write in a league that is *on*."""

from django.test import SimpleTestCase, TestCase

from access import audit
from access.models import AuditEvent
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ANONYMOUS, ON, SHADOW, can, port


class AuditBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.sa = cls.w.user_with("sa", preset="SYSTEM_ADMIN")
        cls.la = cls.w.user_with("la", preset="LEAGUE_ADMIN", league=cls.w.a)

    def fresh(self, actor):
        return self.w.fresh(actor)

    def warm(self, actor, obj):
        """What ``decide()`` has cached by the time the write runs."""
        actor = self.fresh(actor)
        audit.rollout_mode_for(actor, "gameday.edit", obj, None)
        can(actor, "gameday.edit", obj)
        return actor


class TestInstall(SimpleTestCase):
    def test_install_registers_the_recorder_and_its_check(self):
        audit.install()
        assert port._write_audit is audit.record_write
        assert port._write_audit_applies is audit.applies


class TestOff(AuditBase):
    def test_off_writes_nothing_and_asks_nothing_but_the_rows(self):
        actor = self.fresh(self.sa)
        with self.assertNumQueries(1):  # the rollout rows, cached from here on
            assert not audit.applies(actor, "gameday.edit", self.w.gd)
            assert not audit.applies(actor, "gameday.create")
            audit.record_write(actor, "gameday.edit", self.w.gd)
        assert not AuditEvent.objects.exists()

    def test_shadow_is_not_on(self):
        set_rollout(league="all", area="gamedays", mode=SHADOW)
        actor = self.warm(self.sa, self.w.gd)
        with self.assertNumQueries(0):
            assert not audit.applies(actor, "gameday.edit", self.w.gd)
            assert not audit.applies(actor, "gameday.create")
            audit.record_write(actor, "gameday.edit", self.w.gd)
        assert not AuditEvent.objects.exists()


class TestOn(AuditBase):
    def setUp(self):
        set_rollout(league=self.w.a, area="gamedays", mode=ON)

    def test_a_system_admin_write_records_one_row_for_its_insert(self):
        actor = self.warm(self.sa, self.w.gd)
        with self.assertNumQueries(1):  # the insert; rows and grants are cached
            assert audit.applies(actor, "gameday.edit", self.w.gd)
            audit.record_write(actor, "gameday.edit", self.w.gd)
        row = AuditEvent.objects.get()
        assert row.actor_id == self.sa.user_id
        assert row.actor_label == f"user:{self.sa.user_id}"
        assert row.action == "gameday.edit"
        assert row.scope_key == f"league:{self.w.a.pk}"
        assert row.object_ref == f"Gameday:{self.w.gd.pk}"
        assert str(row) == (
            f"user:{self.sa.user_id} gameday.edit Gameday:{self.w.gd.pk} "
            f"league:{self.w.a.pk}"
        )

    def test_a_game_is_recorded_in_its_gamedays_league(self):
        actor = self.warm(self.sa, self.w.g1)
        with self.assertNumQueries(1):
            audit.record_write(actor, "gameday.edit", self.w.g1)
        assert AuditEvent.objects.get().object_ref == f"Gameinfo:{self.w.g1.pk}"

    def test_a_league_admin_write_is_not_recorded(self):
        actor = self.warm(self.la, self.w.gd)
        with self.assertNumQueries(0):
            assert not audit.applies(actor, "gameday.edit", self.w.gd)
            audit.record_write(actor, "gameday.edit", self.w.gd)
        assert not AuditEvent.objects.exists()

    def test_a_league_that_is_off_is_not_recorded(self):
        actor = self.warm(self.sa, self.w.gd_b)
        with self.assertNumQueries(0):
            assert not audit.applies(actor, "gameday.edit", self.w.gd_b)
            audit.record_write(actor, "gameday.edit", self.w.gd_b)
        assert not AuditEvent.objects.exists()

    def test_a_create_may_be_recorded_while_any_league_is_on(self):
        actor = self.fresh(self.sa)
        with self.assertNumQueries(2):  # rows, grants
            assert audit.applies(actor, "gameday.create")
        set_rollout(league=self.w.a, area="gamedays", mode=SHADOW)
        with self.assertNumQueries(1):  # the rows of a new request
            assert not audit.applies(self.fresh(self.sa), "gameday.create")

    def test_an_explicit_league_decides_without_an_object(self):
        actor = self.fresh(self.sa)
        with self.assertNumQueries(2):  # rows, grants
            assert audit.applies(actor, "gameday.create", None, self.w.a)
            assert not audit.applies(actor, "gameday.create", None, self.w.b)

    def test_the_anonymous_and_public_reads_never_apply(self):
        with self.assertNumQueries(0):
            assert not audit.applies(ANONYMOUS, "gameday.edit", self.w.gd)
            assert not audit.applies(self.sa, "gameday.read", self.w.gd)
            audit.record_write(ANONYMOUS, "gameday.edit", self.w.gd)

    def test_rows_are_append_only(self):
        actor = self.warm(self.sa, self.w.gd)
        with self.assertNumQueries(1):
            audit.record_write(actor, "gameday.edit", self.w.gd)
        row = AuditEvent.objects.get()
        with self.assertRaises(ValueError):
            row.save()


class TestObjectRef(SimpleTestCase):
    def test_no_object_is_a_dash(self):
        assert audit.object_ref(None) == "-"
