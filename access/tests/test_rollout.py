from io import StringIO

import pytest
from django.contrib import admin
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.test import RequestFactory, TestCase

from access import actions as catalogue
from access.admin import LeagueRolloutAdmin
from access.models import SYSTEM, Grant, LeagueRollout, RolloutAudit
from access.service import rollout
from access.service.rollout import RolloutError, set_rollout
from access.tests.world import World
from core.authz import OFF, ON, SHADOW, Actor, decide
from gamedays.models import League


class RolloutBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    def two_system_admins(self):
        """R4-6: the admin area needs two active SYSTEM_ADMIN grants."""
        for name in ("sys-one", "sys-two"):
            user = User.objects.create_user(name)
            Grant.objects.grant(user, preset="SYSTEM_ADMIN", by=SYSTEM)

    def mode(self, league, area):
        return LeagueRollout.objects.get(
            scope_key="sys" if league is None else f"league:{league.pk}", area=area
        ).mode


class TestRows(RolloutBase):
    # query-assertion-exempt: rollout rule outcome; the budget is asserted in test_rows_load_in_one_query_per_request and test_budget_is_the_rows_plus_the_grants
    def test_every_league_has_eight_rows_off_and_three_platform_rows(self):
        assert LeagueRollout.objects.filter(league=self.w.a).count() == 8
        assert LeagueRollout.objects.filter(league=None).count() == 3
        assert set(LeagueRollout.objects.values_list("mode", flat=True)) == {OFF}
        assert rollout.missing_rows() == []

    # query-assertion-exempt: rollout rule outcome; the budget is asserted in test_rows_load_in_one_query_per_request and test_budget_is_the_rows_plus_the_grants
    def test_a_new_league_is_seeded_off(self):
        league = League.objects.create(name="Fresh")
        rows = LeagueRollout.objects.filter(league=league)
        assert rows.count() == 8
        assert {r.area for r in rows} == set(catalogue.LEAGUE_AREAS)
        league.name = "Renamed"
        league.save()
        assert rows.count() == 8  # an update seeds nothing

    # query-assertion-exempt: rollout rule outcome; the budget is asserted in test_rows_load_in_one_query_per_request and test_budget_is_the_rows_plus_the_grants
    def test_duplicate_rows_are_rejected_including_platform_ones(self):
        for league in (None, self.w.a):
            area = "misc" if league is None else "gamedays"
            with pytest.raises(IntegrityError), transaction.atomic():
                LeagueRollout.objects.bulk_create(
                    [
                        LeagueRollout(
                            league=league,
                            area=area,
                            mode=OFF,
                            scope_key=(
                                "sys" if league is None else f"league:{league.pk}"
                            ),
                        )
                    ]
                )

    # query-assertion-exempt: rollout rule outcome; the budget is asserted in test_rows_load_in_one_query_per_request and test_budget_is_the_rows_plus_the_grants
    def test_db_rejects_bad_shapes(self):
        bad = [
            dict(
                league=None, area="gamedays", scope_key="sys"
            ),  # league area, no league
            dict(league=self.w.a, area="misc", scope_key=f"league:{self.w.a.pk}"),
            dict(league=self.w.a, area="nope", scope_key=f"league:{self.w.a.pk}"),
            dict(league=self.w.a, area="gamedays", scope_key="sys"),
            dict(league=None, area="misc", scope_key="sys", mode="maybe"),
            # the key must name the row's own league, exactly (case included)
            dict(league=self.w.a, area="scoring", scope_key="league:999999"),
            dict(league=self.w.a, area="scoring", scope_key=f"league:{self.w.b.pk}"),
            dict(league=self.w.a, area="scoring", scope_key=f"league:{self.w.a.pk}x"),
        ]
        LeagueRollout.objects.all().delete()
        for kw in bad:
            with pytest.raises(IntegrityError), transaction.atomic():
                LeagueRollout.objects.bulk_create([LeagueRollout(**kw)])

    # query-assertion-exempt: rollout rule outcome; the budget is asserted in test_rows_load_in_one_query_per_request and test_budget_is_the_rows_plus_the_grants
    def test_league_and_area_are_the_unique_key_whatever_the_derived_key_says(self):
        league = self.w.a
        row = LeagueRollout.objects.get(league=league, area="scoring")
        with pytest.raises(IntegrityError), transaction.atomic():
            LeagueRollout.objects.bulk_create(
                [
                    LeagueRollout(
                        league=league,
                        area="scoring",
                        scope_key=row.scope_key.upper(),  # refused by its own check too
                    )
                ]
            )
        assert LeagueRollout.objects.filter(league=league, area="scoring").count() == 1
        assert self.mode(league, "scoring") == OFF

    # query-assertion-exempt: rollout rule outcome; the budget is asserted in test_rows_load_in_one_query_per_request and test_budget_is_the_rows_plus_the_grants
    def test_missing_row_is_reported_and_means_off(self):
        LeagueRollout.objects.filter(league=self.w.a, area="scoring").delete()
        assert rollout.missing_rows() == [(self.w.a.pk, "scoring")]
        out = StringIO()
        with pytest.raises(CommandError):
            call_command("check_rollout_rows", stdout=out)
        assert "scoring" in out.getvalue()
        actor = Actor()
        assert rollout.rollout_mode_for(actor, "game.score", self.w.g1, None) == OFF
        assert rollout.seed_rows() == 1
        call_command("check_rollout_rows", stdout=StringIO())


class TestMode(RolloutBase):
    def test_modes_follow_the_objects_own_league(self):
        w = self.w
        set_rollout(league=w.a, area="scoring", mode=ON)
        actor = Actor()
        assert rollout.rollout_mode_for(actor, "game.score", w.g1, None) == ON
        assert rollout.rollout_mode_for(actor, "game.score", w.g_b, None) == OFF
        set_rollout(league=w.b, area="scoring", mode=SHADOW)
        assert rollout.rollout_mode_for(Actor(), "game.score", w.g_b, None) == SHADOW

    def test_areas_are_independent(self):
        w = self.w
        set_rollout(league=w.a, area="gamedays", mode=ON)
        assert rollout.rollout_mode_for(Actor(), "gameday.edit", w.gd, None) == ON
        assert rollout.rollout_mode_for(Actor(), "game.score", w.g1, None) == OFF

    def test_explicit_league_wins_and_no_league_is_off(self):
        w = self.w
        set_rollout(league=w.b, area="gamedays", mode=ON)
        assert rollout.rollout_mode_for(Actor(), "gameday.create", None, w.b) == ON
        assert rollout.rollout_mode_for(Actor(), "gameday.create", None, None) == OFF

    # query-assertion-exempt: rollout rule outcome; the budget is asserted in test_rows_load_in_one_query_per_request and test_budget_is_the_rows_plus_the_grants
    def test_a_team_in_two_leagues_takes_the_lowest_mode(self):
        w = self.w
        from gamedays.models import SeasonLeagueTeam

        SeasonLeagueTeam.objects.get_or_create(season=w.season, league=w.b)[
            0
        ].teams.add(w.x)
        set_rollout(league=w.a, area="rosters", mode=ON)
        assert rollout.rollout_mode_for(Actor(), "roster.edit", w.x, None) == OFF
        set_rollout(league=w.b, area="rosters", mode=SHADOW)
        assert rollout.rollout_mode_for(Actor(), "roster.edit", w.x, None) == SHADOW

    def test_platform_actions_use_the_platform_row(self):
        self.two_system_admins()
        set_rollout(league="platform", area="admin", mode=ON)
        assert rollout.rollout_mode_for(Actor(), "league.create", None, None) == ON
        assert rollout.rollout_mode_for(Actor(), "officials.manage", None, None) == OFF

    def test_public_reads_do_not_depend_on_the_switch(self):
        assert rollout.rollout_mode_for(Actor(), "gameday.read", None, None) == ON

    def test_every_catalogue_action_has_an_area(self):
        assert set(catalogue.ACTION_AREA) == set(catalogue.ACTIONS)
        assert {a for a in catalogue.ACTION_AREA.values() if a} <= set(catalogue.AREAS)

    def test_rows_load_in_one_query_per_request(self):
        w, actor = self.w, Actor()
        with self.assertNumQueries(1):
            rollout.rollout_mode_for(actor, "game.score", w.g1, None)
            rollout.rollout_mode_for(actor, "gameday.edit", w.gd, None)
            rollout.rollout_mode_for(actor, "league.create", None, None)


class TestDecideEndToEnd(RolloutBase):
    def test_default_off_is_todays_behaviour(self):
        w = self.w
        sa = w.user_with("sa", preset="SYSTEM_ADMIN")
        assert (
            decide(sa, "game.score", w.g1, legacy=lambda: False) is False
        )  # legacy says no
        assert decide(w.fresh(sa), "game.score", w.g1, legacy=lambda: True) is True

    def test_on_uses_the_kernel_and_skips_legacy(self):
        w = self.w
        set_rollout(league=w.a, area="scoring", mode=ON)
        sa = w.user_with("sa", preset="SYSTEM_ADMIN")

        def legacy():
            raise AssertionError("legacy must not run in on")

        assert decide(sa, "game.score", w.g1, legacy=legacy) is True
        assert decide(w.fresh(Actor()), "game.score", w.g1, legacy=legacy) is False

    def test_mixed_leagues_each_follow_their_own_switch(self):
        w = self.w
        set_rollout(league=w.a, area="scoring", mode=ON)
        nobody = Actor()
        assert (
            decide(nobody, "game.score", w.g1, legacy=lambda: True) is False
        )  # A on: kernel
        assert (
            decide(w.fresh(nobody), "game.score", w.g_b, legacy=lambda: True) is True
        )  # B off

    def test_shadow_logs_and_keeps_legacy(self):
        w = self.w
        set_rollout(league=w.a, area="scoring", mode=SHADOW)
        sa = w.user_with("sa", preset="SYSTEM_ADMIN")
        with self.assertLogs("authz.shadow", "WARNING"):
            assert decide(sa, "game.score", w.g1, legacy=lambda: False) is False

    def test_budget_is_the_rows_plus_the_grants(self):
        w = self.w
        set_rollout(league=w.a, area="scoring", mode=ON)
        sa = w.fresh(w.user_with("sa", preset="SYSTEM_ADMIN"))
        with self.assertNumQueries(
            2
        ):  # rollout rows + grants, once for any number of calls
            decide(sa, "game.score", w.g1, legacy=lambda: False)
            decide(sa, "game.score", w.g2, legacy=lambda: False)

    def test_off_costs_one_query(self):
        w = self.w
        with self.assertNumQueries(1):
            decide(Actor(), "game.score", w.g1, legacy=lambda: True)


class TestAnonymousDecide(RolloutBase):
    # query-assertion-exempt: the shared anonymous actor keeps no cache, so it asks the table each time
    def test_the_shared_anonymous_actor_decides_in_every_mode(self):
        from core.authz import ANONYMOUS

        w = self.w
        for mode in (OFF, SHADOW, ON):
            set_rollout(league=w.a, area="scoring", mode=mode)
            expected = True if mode != ON else False  # on: the kernel refuses
            assert (
                decide(ANONYMOUS, "game.score", w.g1, legacy=lambda: True) is expected
            ), mode
        assert rollout.modes_for(ANONYMOUS)  # a read after a write, no KeyError


class TestSetRollout(RolloutBase):
    def test_set_audits_changes_only(self):
        w = self.w
        user = User.objects.create_user("sa")
        with self.assertNumQueries(8):
            rows = set_rollout(league=w.a, area="gamedays", mode=SHADOW, by=user)
        assert len(rows) == 1
        a = RolloutAudit.objects.get()
        assert (a.scope_key, a.area, a.old_mode, a.new_mode, a.actor_id) == (
            f"league:{w.a.pk}",
            "gamedays",
            OFF,
            SHADOW,
            user.pk,
        )
        assert set_rollout(league=w.a, area="gamedays", mode=SHADOW) == []
        assert RolloutAudit.objects.count() == 1
        assert LeagueRollout.objects.get(league=w.a, area="gamedays").updated_by == user

    # query-assertion-exempt: rollout rule outcome; the budget is asserted in test_rows_load_in_one_query_per_request and test_budget_is_the_rows_plus_the_grants
    def test_all_sets_every_league_and_the_platform(self):
        rows = set_rollout(league="all", area="all", mode=SHADOW)
        assert len(rows) == 2 * 7 + 3  # not team-accounts: it has its own command
        assert LeagueRollout.objects.count() == 2 * 8 + 3
        others = LeagueRollout.objects.exclude(area="team-accounts")
        assert set(others.values_list("mode", flat=True)) == {SHADOW}
        accounts = LeagueRollout.objects.filter(area="team-accounts")
        assert set(accounts.values_list("mode", flat=True)) == {OFF}

    # query-assertion-exempt: rollout rule outcome; the budget is asserted in test_rows_load_in_one_query_per_request and test_budget_is_the_rows_plus_the_grants
    def test_a_bulk_on_leaves_the_admin_gate_alone(self):
        self.two_system_admins()
        set_rollout(league="all", area="all", mode=ON)
        assert self.mode(None, "admin") == OFF
        set_rollout(league="platform", area="admin", mode=ON)
        assert self.mode(None, "admin") == ON

    def test_one_area_across_all_leagues(self):
        rows = set_rollout(league="all", area="scoring", mode=ON)
        assert len(rows) == 2

    def test_invalid_input(self):
        for kw in (
            dict(league="all", area="all", mode="maybe"),
            dict(league="all", area="nope", mode=ON),
            dict(league="platform", area="gamedays", mode=ON),  # no such row
        ):
            with pytest.raises(RolloutError):
                set_rollout(**kw)

    def test_pinned_areas_cannot_drop_while_team_accounts_is_on(self):
        w = self.w
        set_rollout(league="all", area="all", mode=ON)
        set_rollout(league=w.a, area="team-accounts", mode=ON)
        for area in ("scoring", "rosters"):
            with pytest.raises(RolloutError):
                set_rollout(league=w.a, area=area, mode=SHADOW)
            assert self.mode(w.a, area) == ON
        with pytest.raises(RolloutError):
            set_rollout(league="platform", area="misc", mode=OFF)
        # another league without retired accounts can drop
        set_rollout(league=w.b, area="scoring", mode=SHADOW)  # B never retired
        # first reactivate, then the area
        set_rollout(league=w.a, area="team-accounts", mode=SHADOW)
        set_rollout(league=w.a, area="scoring", mode=SHADOW)
        assert self.mode(w.a, "scoring") == SHADOW

    def test_team_accounts_cannot_come_on_before_its_areas(self):
        w = self.w
        with pytest.raises(RolloutError):
            set_rollout(league=w.a, area="team-accounts", mode=ON)

    # query-assertion-exempt: rollout rule outcome; the budget is asserted in test_rows_load_in_one_query_per_request and test_budget_is_the_rows_plus_the_grants
    def test_bulk_rollback_waits_for_the_team_accounts_to_be_reactivated(self):
        w = self.w
        set_rollout(league="all", area="all", mode=ON)
        set_rollout(league=w.a, area="team-accounts", mode=ON)
        with pytest.raises(RolloutError):
            set_rollout(league="all", area="all", mode=SHADOW)
        set_rollout(league=w.a, area="team-accounts", mode=SHADOW)
        set_rollout(league="all", area="all", mode=SHADOW)
        assert self.mode(w.a, "scoring") == SHADOW

    # query-assertion-exempt: rollout rule outcome; the budget is asserted in test_rows_load_in_one_query_per_request and test_budget_is_the_rows_plus_the_grants
    def test_refusal_changes_nothing(self):
        w = self.w
        set_rollout(league="all", area="all", mode=ON)
        set_rollout(league=w.a, area="team-accounts", mode=ON)
        with pytest.raises(RolloutError):
            set_rollout(league="all", area="scoring", mode=OFF)
        assert (
            self.mode(w.b, "scoring") == ON
            and not RolloutAudit.objects.filter(new_mode=OFF).exists()
        )


class TestCommandAndAdmin(RolloutBase):
    def test_set_rollout_command(self):
        out = StringIO()
        call_command(
            "set_rollout",
            league=self.w.a.slug,
            area="scoring",
            mode="shadow",
            stdout=out,
        )
        assert "1 row(s) set to shadow" in out.getvalue()
        assert self.mode(self.w.a, "scoring") == SHADOW
        self.two_system_admins()
        call_command(
            "set_rollout", league="platform", area="admin", mode="on", stdout=out
        )
        assert self.mode(None, "admin") == ON

    # query-assertion-exempt: break-glass command outcome; the write path budget is asserted in test_set_audits_changes_only
    def test_the_command_attributes_the_change_with_as(self):
        user = User.objects.create_user("oncall")
        call_command(
            "set_rollout",
            league=self.w.a.slug,
            area="scoring",
            mode="shadow",
            as_user="oncall",
            stdout=StringIO(),
        )
        audit = RolloutAudit.objects.get()
        assert audit.actor == user
        assert (
            LeagueRollout.objects.get(league=self.w.a, area="scoring").updated_by
            == user
        )
        with pytest.raises(CommandError, match="ghost"):
            call_command(
                "set_rollout",
                league=self.w.a.slug,
                area="scoring",
                mode="on",
                as_user="ghost",
            )

    def test_command_errors(self):
        with pytest.raises(CommandError):
            call_command("set_rollout", league="nope", area="all", mode="on")
        set_rollout(league="all", area="all", mode=ON)
        set_rollout(league=self.w.a, area="team-accounts", mode=ON)
        with pytest.raises(CommandError):
            call_command(
                "set_rollout", league=self.w.a.slug, area="scoring", mode="off"
            )

    # query-assertion-exempt: rollout rule outcome; the budget is asserted in test_rows_load_in_one_query_per_request and test_budget_is_the_rows_plus_the_grants
    def test_admin_actions_set_rows_and_report_refusals(self):
        w = self.w
        ma = LeagueRolloutAdmin(LeagueRollout, admin.site)
        user = User.objects.create_user("su", is_superuser=True, is_staff=True)
        request = RequestFactory().post("/")
        request.user = user
        request.session = {}
        from django.contrib.messages.storage.fallback import FallbackStorage

        request._messages = FallbackStorage(request)
        action = ma.actions[2]  # on
        action(ma, request, LeagueRollout.objects.filter(area="scoring"))
        assert self.mode(w.a, "scoring") == ON
        assert RolloutAudit.objects.filter(actor=user).count() == 2
        set_rollout(league="all", area="all", mode=ON)
        set_rollout(league=w.a, area="team-accounts", mode=ON)
        ma.actions[0](
            ma, request, LeagueRollout.objects.filter(area="scoring")
        )  # off: refused
        assert self.mode(w.a, "scoring") == ON
        # everything at once is one change, judged by its end state: it passes
        ma.actions[1](ma, request, LeagueRollout.objects.all())
        assert set(LeagueRollout.objects.values_list("mode", flat=True)) == {SHADOW}
        assert ma.has_change_permission(request)
        assert not ma.has_add_permission(request) and not ma.has_delete_permission(
            request
        )

    # query-assertion-exempt: rollout rule outcome; the budget is asserted in test_rows_load_in_one_query_per_request and test_budget_is_the_rows_plus_the_grants
    def test_str(self):
        assert str(LeagueRollout.objects.first())
        set_rollout(league="platform", area="misc", mode=SHADOW)
        assert str(RolloutAudit.objects.get()) == "sys misc: off -> shadow"
        with pytest.raises(ValueError):
            RolloutAudit.objects.get().save()

    # query-assertion-exempt: refusal path of a concurrent delete
    def test_a_row_deleted_before_the_lock_is_a_refusal_not_a_crash(self):
        row = LeagueRollout.objects.get(league=self.w.a, area="scoring")
        LeagueRollout.objects.filter(pk=row.pk).delete()
        with pytest.raises(RolloutError, match="deleted"):
            rollout.apply_rollout([row], SHADOW)
