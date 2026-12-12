from unittest import mock

import pytest
from django.contrib import admin
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import RequestFactory, TestCase

from access.admin import GrantAdmin, RoleAuditAdmin
from access.models import SYSTEM, Grant, GrantError, RoleAudit
from access.models.grant import GrantQuerySet
from gamedays.models import League, Team


class GrantBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("u")
        cls.boss = User.objects.create_user("boss")
        cls.league = League.objects.create(name="L1")
        cls.league2 = League.objects.create(name="L2")
        cls.team = Team.objects.create(name="T", description="d", location="x")


class TestGrantShapes(GrantBase):
    def test_grant_derives_keys_and_audits(self):
        Grant.objects.grant(self.boss, preset="SYSTEM_ADMIN", by=SYSTEM)
        RoleAudit.objects.all().delete()
        with self.assertNumQueries(7):  # + the D42 check, + the grantor's grants (R66)
            g, created = Grant.objects.grant(
                self.user, preset="LEAGUE_ADMIN", league=self.league, by=self.boss
            )
        assert created
        assert g.scope_key == f"league:{self.league.pk}"
        assert g.grant_key == "preset:LEAGUE_ADMIN"
        a = RoleAudit.objects.get()
        assert (a.change, a.preset_or_action, a.actor_id, a.subject_id) == (
            "grant",
            "LEAGUE_ADMIN",
            self.boss.pk,
            self.user.pk,
        )

    def test_grant_is_idempotent_and_audits_once(self):
        Grant.objects.grant(self.user, preset="SYSTEM_ADMIN", by=SYSTEM)
        with self.assertNumQueries(1):
            g, created = Grant.objects.grant(
                self.user, preset="SYSTEM_ADMIN", by=SYSTEM
            )
        assert not created
        assert Grant.objects.count() == 1 and RoleAudit.objects.count() == 1

    def test_single_action_grant(self):
        with self.assertNumQueries(5):
            g, _ = Grant.objects.grant(
                self.user, action="game.score", team=self.team, by=SYSTEM
            )
        assert (g.grant_key, g.scope_key) == (
            "action:game.score",
            f"team:{self.team.pk}",
        )

    # query-assertion-exempt: refusals raise before any query; the asserted cost is in the grant tests
    def test_invalid_shapes_refused_by_manager(self):
        bad = [
            dict(),
            dict(preset="SYSTEM_ADMIN", action="game.score"),
            dict(preset="NOPE"),
            dict(preset="SYSTEM_ADMIN", league=self.league),
            dict(preset="LEAGUE_ADMIN"),
            dict(preset="TEAM_MANAGER", league=self.league),
            dict(preset="LEAGUE_ADMIN", league=self.league, team=self.team),
            dict(action="game.score"),  # needs league or team
            dict(action="league.create", league=self.league),
            dict(action="gameday.read"),  # public, not grantable
            dict(action="nope", league=self.league),
            dict(action="gameday.edit", team=self.team),
        ]
        for kw in bad:
            with self.subTest(kw=kw), pytest.raises(GrantError):
                Grant.objects.grant(self.user, **kw, by=SYSTEM)
        assert Grant.objects.count() == 0 and RoleAudit.objects.count() == 0

    # query-assertion-exempt: asserts DB constraints, not a query budget
    def test_db_rejects_invalid_rows_bypassing_python(self):
        rows = [
            dict(
                preset="SYSTEM_ADMIN",
                action="game.score",
                scope_key="sys",
                grant_key="preset:SYSTEM_ADMIN",
            ),
            dict(scope_key="sys", grant_key="x"),
            dict(
                preset="LEAGUE_ADMIN", scope_key="sys", grant_key="preset:LEAGUE_ADMIN"
            ),
            dict(
                preset="SYSTEM_ADMIN",
                league_id=self.league.pk,
                scope_key=f"league:{self.league.pk}",
                grant_key="preset:SYSTEM_ADMIN",
            ),
            dict(
                preset="TEAM_MANAGER",
                league_id=self.league.pk,
                scope_key=f"league:{self.league.pk}",
                grant_key="preset:TEAM_MANAGER",
            ),
            dict(preset="BOGUS", scope_key="sys", grant_key="preset:BOGUS"),
            dict(
                preset="SYSTEM_ADMIN",
                scope_key="league:1",
                grant_key="preset:SYSTEM_ADMIN",
            ),
            dict(
                preset="SYSTEM_ADMIN", scope_key="sys", grant_key="action:SYSTEM_ADMIN"
            ),
            dict(
                action="game.score",
                league_id=self.league.pk,
                team_id=self.team.pk,
                scope_key="team:1",
                grant_key="action:game.score",
            ),
        ]
        for kw in rows:
            with (
                self.subTest(kw=kw),
                pytest.raises(IntegrityError),
                transaction.atomic(),
            ):
                models_qs = Grant.objects.model._base_manager
                models_qs.bulk_create([Grant(user=self.user, **kw)])

    # query-assertion-exempt: asserts DB constraints, not a query budget
    def test_duplicate_sys_and_league_rows_rejected(self):
        Grant.objects.grant(self.user, preset="SYSTEM_ADMIN", by=SYSTEM)
        Grant.objects.grant(
            self.user, preset="LEAGUE_ADMIN", league=self.league, by=SYSTEM
        )
        for kw in (
            dict(
                preset="SYSTEM_ADMIN", scope_key="sys", grant_key="preset:SYSTEM_ADMIN"
            ),
            dict(
                preset="LEAGUE_ADMIN",
                league_id=self.league.pk,
                scope_key=f"league:{self.league.pk}",
                grant_key="preset:LEAGUE_ADMIN",
            ),
        ):
            with pytest.raises(IntegrityError), transaction.atomic():
                Grant.objects.model._base_manager.bulk_create(
                    [Grant(user=self.user, **kw)]
                )
        # the same preset in another league is fine
        Grant.objects.grant(
            self.user, preset="LEAGUE_ADMIN", league=self.league2, by=SYSTEM
        )


class TestBulkAndUpdate(GrantBase):
    # query-assertion-exempt: asserts key derivation; the data check, not a budget
    def test_bulk_create_derives_keys(self):
        Grant.objects.bulk_create(
            [
                Grant(
                    user=self.user,
                    preset="LEAGUE_ADMIN",
                    league=self.league,
                    scope_key="wrong",
                )
            ]
        )
        g = Grant.objects.get()
        assert g.scope_key == f"league:{self.league.pk}"
        assert g.grant_key == "preset:LEAGUE_ADMIN"

    # query-assertion-exempt: refusal raises before any query
    def test_bulk_create_refuses_invalid(self):
        with pytest.raises(GrantError):
            Grant.objects.bulk_create([Grant(user=self.user, preset="LEAGUE_ADMIN")])

    # query-assertion-exempt: asserts pass-through of a plain update, not a budget
    def test_update_of_plain_field_passes_through(self):
        Grant.objects.grant(self.user, preset="SYSTEM_ADMIN", by=SYSTEM)
        assert Grant.objects.update(created_by=self.boss) == 1
        assert Grant.objects.get().created_by_id == self.boss.pk

    # query-assertion-exempt: asserts key re-derivation; admin-only maintenance path
    def test_update_of_identity_rederives_keys(self):
        Grant.objects.grant(
            self.user, preset="LEAGUE_ADMIN", league=self.league, by=SYSTEM
        )
        assert Grant.objects.update(league=self.league2) == 1
        assert Grant.objects.get().scope_key == f"league:{self.league2.pk}"

    # query-assertion-exempt: refusal raises before any write
    def test_update_of_identity_refuses_invalid(self):
        Grant.objects.grant(
            self.user, preset="LEAGUE_ADMIN", league=self.league, by=SYSTEM
        )
        with pytest.raises(GrantError):
            Grant.objects.update(team=self.team)
        assert Grant.objects.get().scope_key == f"league:{self.league.pk}"


class TestRevokeAndDelete(GrantBase):
    def test_revoke_deletes_and_audits(self):
        g, _ = Grant.objects.grant(self.user, preset="SYSTEM_ADMIN", by=SYSTEM)
        Grant.objects.grant(self.boss, preset="SYSTEM_ADMIN", by=SYSTEM)
        with self.assertNumQueries(5):  # + the grantor's grants (R66), + the stored row
            Grant.objects.revoke(g, by=self.boss)
        assert not Grant.objects.filter(user=self.user).exists()
        assert list(
            RoleAudit.objects.filter(subject=self.user).values_list("change", flat=True)
        ) == ["revoke", "grant"]

    # query-assertion-exempt: refusal raises before any query
    def test_queryset_and_instance_delete_refused(self):
        g, _ = Grant.objects.grant(self.user, preset="SYSTEM_ADMIN", by=SYSTEM)
        with pytest.raises(GrantError):
            Grant.objects.all().delete()
        with pytest.raises(GrantError):
            g.delete()
        assert Grant.objects.count() == 1

    # query-assertion-exempt: asserts cascade semantics, not a budget
    def test_deleting_the_user_cascades_but_audit_stays(self):
        Grant.objects.grant(self.user, preset="SYSTEM_ADMIN", by=SYSTEM)
        uid = self.user.pk
        self.user.delete()
        assert not Grant.objects.exists()
        rows = list(RoleAudit.objects.order_by("pk"))
        assert [(r.change, r.subject_id, r.subject_label) for r in rows] == [
            ("grant", None, f"user:{uid}"),
            ("revoke", None, f"user:{uid}"),
        ]

    # query-assertion-exempt: asserts the protection, not a budget
    def test_a_league_or_team_with_grants_cannot_be_deleted(self):
        lg, _ = Grant.objects.grant(
            self.user, preset="LEAGUE_ADMIN", league=self.league, by=SYSTEM
        )
        tg, _ = Grant.objects.grant(
            self.user, preset="TEAM_MANAGER", team=self.team, by=SYSTEM
        )
        with pytest.raises(ProtectedError):
            self.league.delete()
        with pytest.raises(ProtectedError):
            self.team.delete()
        Grant.objects.revoke(lg, by=SYSTEM)
        Grant.objects.revoke(tg, by=SYSTEM)
        self.league.delete()
        self.team.delete()
        assert RoleAudit.objects.filter(change="revoke").count() == 2

    # query-assertion-exempt: asserts audit coverage of every write path
    def test_every_write_path_audits(self):
        Grant.objects.create(
            user=self.user, preset="SYSTEM_ADMIN", created_by=self.boss
        )
        a = RoleAudit.objects.get()
        assert (a.change, a.actor_id) == ("grant", self.boss.pk)
        Grant(user=self.boss, preset="SYSTEM_ADMIN").save()
        Grant.objects.bulk_create(
            [Grant(user=self.boss, preset="LEAGUE_ADMIN", league=self.league)]
        )
        assert RoleAudit.objects.filter(change="grant").count() == 3
        Grant.objects.filter(user=self.boss, preset="LEAGUE_ADMIN").update(
            league=self.league2
        )
        assert [
            (r.change, r.scope_key) for r in RoleAudit.objects.order_by("-pk")[:2][::-1]
        ] == [
            ("revoke", f"league:{self.league.pk}"),
            ("grant", f"league:{self.league2.pk}"),
        ]
        g = Grant.objects.get(user=self.boss, preset="SYSTEM_ADMIN")
        g.save()  # saving an unchanged row writes no audit row
        assert RoleAudit.objects.filter(change="grant").count() == 4

    # query-assertion-exempt: refusal raises before any write
    def test_save_refuses_to_re_scope_a_loaded_row(self):
        Grant.objects.grant(
            self.user, preset="LEAGUE_ADMIN", league=self.league, by=SYSTEM
        )
        count = RoleAudit.objects.count()
        g = Grant.objects.get()
        g.league = self.league2
        with pytest.raises(GrantError, match="update"):
            g.save()
        g = Grant.objects.get()
        g.user = self.boss
        with pytest.raises(GrantError, match="user_id"):
            g.save()
        assert RoleAudit.objects.count() == count
        assert Grant.objects.get().scope_key == f"league:{self.league.pk}"
        # a row loaded without the identity fields compares only what it has
        g = Grant.objects.only("created_by").get()
        g.save()

    # query-assertion-exempt: refusal raises before any write
    def test_bulk_create_refuses_conflict_flags(self):
        row = Grant(user=self.user, preset="SYSTEM_ADMIN")
        for flag in ("ignore_conflicts", "update_conflicts"):
            with pytest.raises(GrantError):
                Grant.objects.bulk_create([row], **{flag: True})
        assert not Grant.objects.filter(user=self.user).exists()

    # query-assertion-exempt: refusal raises before any write
    def test_update_cannot_set_derived_keys_or_slip_past_validation(self):
        Grant.objects.grant(
            self.user, preset="LEAGUE_ADMIN", league=self.league, by=SYSTEM
        )
        Grant.objects.update(scope_key="league:999", grant_key="preset:SYSTEM_ADMIN")
        g = Grant.objects.get()
        assert (g.scope_key, g.grant_key) == (
            f"league:{self.league.pk}",
            "preset:LEAGUE_ADMIN",
        )

    # query-assertion-exempt: asserts DB constraints, not a budget
    def test_db_binds_keys_to_the_row(self):
        base = Grant.objects.model._base_manager
        wrong = [
            dict(
                preset="LEAGUE_ADMIN",
                league_id=self.league.pk,
                scope_key="league:99999",
                grant_key="preset:LEAGUE_ADMIN",
            ),
            dict(
                preset="LEAGUE_ADMIN",
                league_id=self.league.pk,
                scope_key=f"league:{self.league.pk}x",
                grant_key="preset:LEAGUE_ADMIN",
            ),
            dict(
                preset="TEAM_MANAGER",
                team_id=self.team.pk,
                scope_key=f"team:{self.team.pk}",
                grant_key="preset:LEAGUE_ADMIN",
            ),
            dict(
                action="game.score",
                team_id=self.team.pk,
                scope_key=f"team:{self.team.pk}",
                grant_key="action:gameday.edit",
            ),
        ]
        for kw in wrong:
            with (
                self.subTest(kw=kw),
                pytest.raises(IntegrityError),
                transaction.atomic(),
            ):
                base.bulk_create([Grant(user=self.user, **kw)])

    # query-assertion-exempt: asserts a lost race returns the existing grant
    def test_a_lost_race_returns_the_existing_grant(self):
        first, _ = Grant.objects.grant(self.user, preset="SYSTEM_ADMIN", by=SYSTEM)
        # the existence check misses (as if the other writer committed after it)
        with mock.patch.object(GrantQuerySet, "first", return_value=None):
            g, created = Grant.objects.grant(
                self.user, preset="SYSTEM_ADMIN", by=SYSTEM
            )
        assert not created and g.pk == first.pk
        assert Grant.objects.count() == 1 and RoleAudit.objects.count() == 1


class TestAuditAndAdmin(GrantBase):
    # query-assertion-exempt: asserts the model guard, not a budget
    def test_audit_is_append_only(self):
        Grant.objects.grant(self.user, preset="SYSTEM_ADMIN", by=SYSTEM)
        a = RoleAudit.objects.get()
        with pytest.raises(ValueError):
            a.save()
        assert str(a) == "grant SYSTEM_ADMIN sys"

    # query-assertion-exempt: asserts __str__, not a budget
    def test_str(self):
        g, _ = Grant.objects.grant(self.user, preset="SYSTEM_ADMIN", by=SYSTEM)
        assert "SYSTEM_ADMIN" in str(g)

    def test_admin_is_read_only_and_superuser_only(self):
        req = RequestFactory().get("/")
        for model, cls in ((Grant, GrantAdmin), (RoleAudit, RoleAuditAdmin)):
            ma = cls(model, admin.site)
            req.user = User(is_active=True, is_superuser=True)
            assert ma.has_view_permission(req) and ma.has_module_permission(req)
            assert not ma.has_add_permission(req)
            assert not ma.has_change_permission(req)
            assert not ma.has_delete_permission(req)
            req.user = User(is_active=True, is_staff=True, is_superuser=False)
            assert not ma.has_view_permission(req)
            assert not ma.has_module_permission(req)


class TestSharedAccountsNeverManagePeople(TestCase):
    """D42 on every write path of the kernel, not only on the role pages."""

    @classmethod
    def setUpTestData(cls):
        from access.tests.world import World
        from gamedays.models import Association

        cls.w = World()
        cls.account = User.objects.create_user("x")  # = team X's name
        cls.held = User.objects.create_user("held")
        Grant.objects.grant(cls.held, preset="TEAM_ACCOUNT", team=cls.w.y, by=SYSTEM)
        Association.objects.create(abbr="AFV", name="Verband")
        cls.association = User.objects.create_user("afv")
        cls.person = User.objects.create_user("person")

    def test_grant_refuses_people_manage_for_a_shared_account(self):
        w = self.w
        for user in (self.account, self.held, self.association):
            for kind in (
                {"preset": "TEAM_MANAGER", "team": w.x},
                {"preset": "LEAGUE_ADMIN", "league": w.a},
                {"action": "people.manage", "team": w.x},
                {"preset": "SYSTEM_ADMIN"},
            ):
                # the existing grant; savepoint, insert, the D42 check of the
                # combined state, rollback, release
                with self.assertNumQueries(6):
                    with pytest.raises(GrantError, match="D42"):
                        Grant.objects.grant(user, by=SYSTEM, **kind)
        # what carries no people.manage stays possible
        assert Grant.objects.grant(
            self.account, by=SYSTEM, preset="SCOREKEEPER", team=w.x
        )[1]

    def test_bulk_create_and_update_refuse_too(self):
        w = self.w
        # savepoint, insert, the D42 check, rollback, release
        with self.assertNumQueries(5):
            with pytest.raises(GrantError, match="D42"):
                Grant.objects.bulk_create(
                    [Grant(user=self.account, preset="TEAM_MANAGER", team=w.x)]
                )
        row, _ = Grant.objects.grant(
            self.account, by=SYSTEM, action="roster.read", team=w.x
        )
        with pytest.raises(GrantError, match="D42"):
            Grant.objects.filter(pk=row.pk).update(action="people.manage")
        assert Grant.objects.get(pk=row.pk).action == "roster.read"

    def test_a_people_manager_is_never_made_a_team_account(self):
        w = self.w
        Grant.objects.grant(self.person, by=SYSTEM, preset="TEAM_MANAGER", team=w.x)
        # the existing grant; savepoint, insert, the D42 check, rollback, release
        with self.assertNumQueries(6):
            with pytest.raises(GrantError, match="D42"):
                Grant.objects.grant(
                    self.person, by=SYSTEM, preset="TEAM_ACCOUNT", team=w.y
                )


class TestSharedAccountsMultiRowWrites(TestCase):
    """D42 judges the combined state of one write (#2988 round 3)."""

    @classmethod
    def setUpTestData(cls):
        from access.tests.world import World

        cls.w = World()
        cls.person = User.objects.create_user("person")

    def test_bulk_create_of_both_rows_is_refused_and_rolled_back(self):
        w = self.w
        # savepoint, insert, the D42 check, rollback, release
        with self.assertNumQueries(5):
            with pytest.raises(GrantError, match="D42"):
                Grant.objects.bulk_create(
                    [
                        Grant(user=self.person, preset="TEAM_ACCOUNT", team=w.y),
                        Grant(user=self.person, preset="TEAM_MANAGER", team=w.x),
                    ]
                )
        assert not Grant.objects.filter(user=self.person).exists()
        assert not RoleAudit.objects.filter(subject=self.person).exists()

    def test_a_two_row_update_is_refused_and_rolled_back(self):
        w = self.w
        one = User.objects.create_user("one")
        two = User.objects.create_user("two")
        Grant.objects.grant(one, by=SYSTEM, preset="TEAM_ACCOUNT", team=w.y)
        Grant.objects.grant(two, by=SYSTEM, preset="TEAM_MANAGER", team=w.x)
        audits = RoleAudit.objects.count()
        rows = Grant.objects.filter(user__in=[one, two])
        # each row alone is fine on its holder; moved onto one user together,
        # they make a team account with people.manage
        # load, savepoint, the update, the D42 check, rollback, release
        with self.assertNumQueries(6):
            with pytest.raises(GrantError, match="D42"):
                rows.update(user=self.person)
        assert not Grant.objects.filter(user=self.person).exists()
        assert RoleAudit.objects.count() == audits
