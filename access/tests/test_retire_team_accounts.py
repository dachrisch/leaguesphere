"""``retire_team_accounts`` (R4-4, D21, pre-checks E1-E3).

A league's shared team accounts may be retired (``is_active = False``) only
when every team has a personal team manager, every team that officiates has a
personal scorer, and the league's ``scoring``/``rosters`` and the platform
``misc`` area are on. The league's ``team-accounts`` rollout row records the
retirement; ``--reactivate`` reverses it, for one team too (match-day fallback).
"""

from io import StringIO
from unittest import mock

import pytest
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from access.models import SYSTEM, Grant, LeagueRollout
from access.service.rollout import RolloutError, set_rollout
from access.tests.world import World
from core.authz import OFF, ON
from gamedays.models import Association, SeasonLeagueTeam, Team


class RetireBase(TestCase):
    """World A holds X and Y (g1/official X, g2/official Y, g_other/X), B holds Z.

    Seeded like ``seed_roles`` does it (D42): team accounts named like their
    team and holding ``TEAM_ACCOUNT``, personal team managers on X and Y.
    """

    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    def setUp(self):
        self.account_x = User.objects.create_user("X", password="pw-x")
        self.account_y = User.objects.create_user("Y", password="pw-y")
        self.account_z = User.objects.create_user("Z", password="pw-z")
        for account, team in (
            (self.account_x, self.w.x),
            (self.account_y, self.w.y),
            (self.account_z, self.w.z),
        ):
            Grant.objects.grant(account, preset="TEAM_ACCOUNT", team=team, by=SYSTEM)
        self.tm_x = User.objects.create_user("tm-x")
        self.tm_y = User.objects.create_user("tm-y")
        Grant.objects.grant(self.tm_x, preset="TEAM_MANAGER", team=self.w.x, by=SYSTEM)
        Grant.objects.grant(self.tm_y, preset="TEAM_MANAGER", team=self.w.y, by=SYSTEM)
        for area in ("scoring", "rosters"):
            set_rollout(league=self.w.a, area=area, mode=ON)
        set_rollout(league="platform", area="misc", mode=ON)

    def run_command(self, *args, league=None):
        out = StringIO()
        call_command(
            "retire_team_accounts",
            "--league",
            (league or self.w.a).slug,
            *args,
            stdout=out,
        )
        return out.getvalue()

    def revoke(self, user, team):
        Grant.objects.revoke(Grant.objects.get(user=user, team=team), by=SYSTEM)

    def mode(self, league, area):
        return LeagueRollout.objects.get(
            scope_key="sys" if league is None else f"league:{league.pk}", area=area
        ).mode

    def active(self, user):
        user.refresh_from_db()
        return user.is_active


class TestRefusals(RetireBase):
    # query-assertion-exempt: management command; the fixed check cost is asserted in TestDryRun.test_a_dry_run_costs_a_fixed_number_of_queries
    def test_refuses_without_a_personal_team_manager(self):
        # X keeps a personal scorer, so only the team-manager blocker fires
        Grant.objects.grant(
            User.objects.create_user("sk-x"),
            preset="SCOREKEEPER",
            team=self.w.x,
            by=SYSTEM,
        )
        self.revoke(self.tm_x, self.w.x)
        with pytest.raises(CommandError) as error:
            self.run_command()
        message = str(error.value)
        assert "team X has no accepted personal TEAM_MANAGER" in message
        assert "game.score" not in message
        assert self.active(self.account_x)
        assert self.mode(self.w.a, "team-accounts") == OFF

    # query-assertion-exempt: management command; the fixed check cost is asserted in TestDryRun.test_a_dry_run_costs_a_fixed_number_of_queries
    def test_an_inactive_manager_does_not_count(self):
        User.objects.filter(pk=self.tm_x.pk).update(is_active=False)
        with pytest.raises(CommandError) as error:
            self.run_command()
        assert "team X has no accepted personal TEAM_MANAGER" in str(error.value)

    # query-assertion-exempt: management command; the fixed check cost is asserted in TestDryRun.test_a_dry_run_costs_a_fixed_number_of_queries
    def test_a_shared_account_is_neither_manager_nor_scorer(self):
        # D42: a team account is one password for several people
        Grant.objects.grant(
            self.account_x, preset="SCOREKEEPER", team=self.w.x, by=SYSTEM
        )
        self.revoke(self.tm_x, self.w.x)
        with pytest.raises(CommandError) as error:
            self.run_command()
        message = str(error.value)
        assert "team X has no accepted personal TEAM_MANAGER" in message
        assert "team X officiates games and has no accepted person" in message

    def test_refuses_when_an_officiating_team_has_no_scorer(self):
        # a guest team officiates a game of league A
        self.w.game(self.w.gd, officials=self.w.z, plays=(self.w.x, self.w.y))
        with pytest.raises(CommandError) as error:
            self.run_command()
        message = str(error.value)
        assert "team Z officiates games and has no accepted person" in message
        assert "game.score" in message
        assert "TEAM_MANAGER" not in message  # X and Y are ready

    # query-assertion-exempt: management command; the fixed check cost is asserted in TestDryRun.test_a_dry_run_costs_a_fixed_number_of_queries
    def test_a_scorekeeper_satisfies_the_scorer_check(self):
        self.w.game(self.w.gd, officials=self.w.z, plays=(self.w.x, self.w.y))
        Grant.objects.grant(
            User.objects.create_user("sk-z"),
            preset="SCOREKEEPER",
            team=self.w.z,
            by=SYSTEM,
        )
        assert "retired" in self.run_command()

    def test_refuses_while_a_league_area_is_not_on(self):
        for area in ("scoring", "rosters"):
            with self.subTest(area=area):
                set_rollout(league=self.w.a, area=area, mode=OFF)
                with pytest.raises(CommandError) as error:
                    self.run_command()
                message = str(error.value)
                assert f"league area {area} is not on" in message
                assert "platform area" not in message
                set_rollout(league=self.w.a, area=area, mode=ON)

    def test_refuses_while_the_platform_misc_area_is_not_on(self):
        set_rollout(league="platform", area="misc", mode=OFF)
        with pytest.raises(CommandError) as error:
            self.run_command()
        message = str(error.value)
        assert "platform area misc is not on" in message
        assert "league area" not in message

    def test_every_blocker_is_listed(self):
        self.w.game(self.w.gd, officials=self.w.z, plays=(self.w.x, self.w.y))
        self.revoke(self.tm_x, self.w.x)
        set_rollout(league="platform", area="misc", mode=OFF)
        with pytest.raises(CommandError) as error:
            self.run_command()
        message = str(error.value)
        assert "team X has no accepted personal TEAM_MANAGER" in message
        assert "team X officiates games and has no accepted person" in message
        assert "team Z officiates games and has no accepted person" in message
        assert "platform area misc is not on" in message


class TestDryRun(RetireBase):
    def test_lists_the_blockers_and_writes_nothing(self):
        self.w.game(self.w.gd, officials=self.w.z, plays=(self.w.x, self.w.y))
        self.revoke(self.tm_y, self.w.y)
        set_rollout(league="platform", area="misc", mode=OFF)
        out = self.run_command("--dry-run")
        assert "dry run" in out
        assert "team Y has no accepted personal TEAM_MANAGER" in out
        assert "team Y officiates games and has no accepted person" in out
        assert "team Z officiates games and has no accepted person" in out
        assert "platform area misc is not on" in out
        assert "would retire team account X" in out
        assert self.active(self.account_x) and self.active(self.account_y)
        assert self.mode(self.w.a, "team-accounts") == OFF

    def test_when_ready_lists_the_accounts_that_would_retire(self):
        out = self.run_command("--dry-run")
        assert "would retire team account X" in out
        assert "would retire team account Y" in out
        assert "Z" not in out  # another league's account
        assert self.active(self.account_x) and self.active(self.account_y)
        assert self.mode(self.w.a, "team-accounts") == OFF

    def test_a_dry_run_costs_a_fixed_number_of_queries(self):
        """The checks do not run one query per team or per account."""
        with self.assertNumQueries(15):
            self.run_command("--dry-run")
        row = SeasonLeagueTeam.objects.get(season=self.w.season, league=self.w.a)
        for n in range(5):
            team = Team.objects.create(
                name=f"extra-{n}", description=f"extra-{n}", location="x"
            )
            row.teams.add(team)
            Grant.objects.grant(
                User.objects.create_user(f"tm-extra-{n}"),
                preset="TEAM_MANAGER",
                team=team,
                by=SYSTEM,
            )
            User.objects.create_user(f"extra-{n}")  # a team account by name
        with self.assertNumQueries(15):
            self.run_command("--dry-run")


class TestRetire(RetireBase):
    # query-assertion-exempt: one-off management command; its cost is the
    # league's teams and accounts, not a request path
    def test_retires_the_league_s_accounts_and_turns_the_area_on(self):
        out = self.run_command()
        assert "retired team account X" in out
        assert "retired team account Y" in out
        assert not self.active(self.account_x)
        assert not self.active(self.account_y)
        assert self.active(self.account_z)  # another league: untouched
        assert self.mode(self.w.a, "team-accounts") == ON
        assert self.mode(self.w.b, "team-accounts") == OFF

    def test_a_retired_team_account_cannot_log_in(self):
        assert authenticate(username="X", password="pw-x") is not None
        self.run_command()
        assert authenticate(username="X", password="pw-x") is None

    # query-assertion-exempt: management command; the fixed check cost is asserted in TestDryRun.test_a_dry_run_costs_a_fixed_number_of_queries
    def test_a_grant_marked_team_account_is_retired_with_another_name(self):
        shared = User.objects.create_user("shared-y")
        Grant.objects.grant(shared, preset="TEAM_ACCOUNT", team=self.w.y, by=SYSTEM)
        self.run_command()
        assert not self.active(shared)

    def test_a_second_run_retires_nobody_new(self):
        self.run_command()
        out = self.run_command()
        assert "retired" not in out.replace("0 team account(s) retired", "")
        assert "0 team account(s) retired" in out

    # query-assertion-exempt: management command; the fixed check cost is asserted in TestDryRun.test_a_dry_run_costs_a_fixed_number_of_queries
    def test_per_league_scoping(self):
        Grant.objects.grant(
            User.objects.create_user("tm-z"),
            preset="TEAM_MANAGER",
            team=self.w.z,
            by=SYSTEM,
        )
        set_rollout(league=self.w.b, area="scoring", mode=ON)
        set_rollout(league=self.w.b, area="rosters", mode=ON)
        self.run_command(league=self.w.b)
        assert not self.active(self.account_z)
        assert self.active(self.account_x) and self.active(self.account_y)
        assert self.mode(self.w.b, "team-accounts") == ON
        assert self.mode(self.w.a, "team-accounts") == OFF

    def test_a_refused_area_change_rolls_the_accounts_back(self):
        with mock.patch(
            "access.management.commands.retire_team_accounts.apply_rollout",
            side_effect=RolloutError("team-accounts is on: ..."),
        ):
            with pytest.raises(CommandError) as error:
                self.run_command()
        assert "team-accounts" in str(error.value)
        assert self.active(self.account_x) and self.active(self.account_y)
        assert self.mode(self.w.a, "team-accounts") == OFF


class TestReactivate(RetireBase):
    def test_reverses_the_retirement(self):
        self.run_command()
        out = self.run_command("--reactivate")
        assert "reactivated team account X" in out
        assert self.active(self.account_x) and self.active(self.account_y)
        assert self.mode(self.w.a, "team-accounts") == OFF
        assert authenticate(username="X", password="pw-x") is not None

    def test_one_team_keeps_the_area_on(self):
        self.run_command()
        out = self.run_command("--reactivate", "--team", "Y")
        assert "reactivated team account Y" in out
        assert not self.active(self.account_x)
        assert self.active(self.account_y)
        assert self.mode(self.w.a, "team-accounts") == ON

    def test_one_team_by_id(self):
        self.run_command()
        out = self.run_command("--reactivate", "--team", str(self.w.y.pk))
        assert "reactivated team account Y" in out
        assert not self.active(self.account_x)

    def test_a_second_team_reversal_changes_nothing(self):
        self.run_command()
        self.run_command("--reactivate", "--team", "Y")
        out = self.run_command("--reactivate", "--team", "Y")
        assert "0 team account(s) reactivated" in out
        assert self.mode(self.w.a, "team-accounts") == ON

    # query-assertion-exempt: refuses before any write, one-off reversal
    def test_reactivate_without_a_row_is_refused(self):
        LeagueRollout.objects.filter(league=self.w.a, area="team-accounts").delete()
        with pytest.raises(CommandError) as error:
            self.run_command("--reactivate")
        assert "team-accounts is not on" in str(error.value)

    def test_no_retirement_is_refused(self):
        with pytest.raises(CommandError) as error:
            self.run_command("--reactivate")
        assert "team-accounts is not on" in str(error.value)

    def test_team_needs_reactivate(self):
        with pytest.raises(CommandError) as error:
            self.run_command("--team", "Y")
        assert "--reactivate" in str(error.value)

    def test_an_unknown_team_is_refused(self):
        self.run_command()
        with pytest.raises(CommandError) as error:
            self.run_command("--reactivate", "--team", "nope")
        assert "nope" in str(error.value)

    def test_another_league_s_team_is_refused(self):
        self.run_command()
        with pytest.raises(CommandError) as error:
            self.run_command("--reactivate", "--team", "Z")
        assert "Z" in str(error.value)

    def test_dry_run_writes_nothing(self):
        self.run_command()
        out = self.run_command("--reactivate", "--dry-run")
        assert "would reactivate team account X" in out
        assert not self.active(self.account_x)
        assert self.mode(self.w.a, "team-accounts") == ON


class TestArguments(RetireBase):
    def test_an_unknown_league_is_refused(self):
        with pytest.raises(CommandError) as error:
            call_command("retire_team_accounts", "--league", "nope", stdout=StringIO())
        assert "nope" in str(error.value)


class TestCrossLeague(RetireBase):
    """A shared account is one password for every team it belongs to: retiring
    it for one league cuts the other off, and the other league cannot
    reactivate it while its own team-accounts area is off."""

    def setUp(self):
        super().setUp()
        # X's account also serves a team of league B
        Grant.objects.grant(
            self.account_x, preset="TEAM_ACCOUNT", team=self.w.z, by=SYSTEM
        )

    def test_a_real_run_refuses_it_by_default(self):
        with pytest.raises(CommandError) as error:
            self.run_command()
        message = str(error.value)
        assert "cross-league account X" in message
        assert "league b" in message
        assert "--allow-cross-league" in message
        # nothing written
        assert self.active(self.account_x) and self.active(self.account_y)
        assert self.mode(self.w.a, "team-accounts") == OFF

    def test_the_flag_retires_it_anyway(self):
        self.run_command("--allow-cross-league")
        assert not self.active(self.account_x)
        assert not self.active(self.account_y)
        assert self.mode(self.w.a, "team-accounts") == ON

    def test_the_dry_run_lists_it_as_cross_league(self):
        out = self.run_command("--dry-run")
        assert "cross-league" in out
        assert "league b" in out
        assert self.active(self.account_x)

    def test_a_league_own_account_is_not_cross_league(self):
        out = self.run_command("--dry-run")
        # X also serves league B; Z is B's own account and stays unmarked
        assert "cross-league: also in league b" in out
        assert "team account Z" not in out


class TestTheRemainingGaps(RetireBase):
    # query-assertion-exempt: refuses before any write, one-off reversal
    def test_reactivate_with_an_off_row_is_refused(self):
        # an account deactivated by something else is not re-enabled
        User.objects.filter(pk=self.account_x.pk).update(is_active=False)
        with pytest.raises(CommandError) as error:
            self.run_command("--reactivate")
        assert "team-accounts is not on" in str(error.value)
        assert not self.active(self.account_x)

    # query-assertion-exempt: management command; the fixed check cost is asserted in TestDryRun.test_a_dry_run_costs_a_fixed_number_of_queries
    def test_a_single_action_scorer_counts(self):
        Grant.objects.grant(
            User.objects.create_user("score-x"),
            action="game.score",
            team=self.w.x,
            by=SYSTEM,
        )
        self.revoke(self.tm_x, self.w.x)
        with pytest.raises(CommandError) as error:
            self.run_command()
        message = str(error.value)
        assert "team X has no accepted personal TEAM_MANAGER" in message
        assert "game.score" not in message

    # query-assertion-exempt: management command; the fixed check cost is asserted in TestDryRun.test_a_dry_run_costs_a_fixed_number_of_queries
    def test_an_association_account_is_not_a_team_account(self):
        # D42 counts it shared, but it belongs to no team: never retired here
        Association.objects.create(abbr="assoc", name="Association")
        account = User.objects.create_user("assoc")
        self.run_command()
        assert self.active(account)

    def test_a_refused_area_change_rolls_the_reactivation_back(self):
        self.run_command()
        with mock.patch(
            "access.management.commands.retire_team_accounts.apply_rollout",
            side_effect=RolloutError("team-accounts is on: ..."),
        ):
            with pytest.raises(CommandError) as error:
                self.run_command("--reactivate")
        assert "team-accounts" in str(error.value)
        assert not self.active(self.account_x) and not self.active(self.account_y)
        assert self.mode(self.w.a, "team-accounts") == ON


class TestCrossLeagueByName(RetireBase):
    """The legacy shape (D42/B6): a team account is a user named like its team,
    no TEAM_ACCOUNT grant needed. X's team plays in league B too, so retiring
    it for A would lock B out exactly like the grant shape."""

    def setUp(self):
        super().setUp()
        SeasonLeagueTeam.objects.get(season=self.w.season, league=self.w.b).teams.add(
            self.w.x
        )
        Grant.objects.revoke(
            Grant.objects.get(user=self.account_x, preset="TEAM_ACCOUNT"), by=SYSTEM
        )

    def test_a_name_only_account_reaching_another_league_is_refused(self):
        with pytest.raises(CommandError) as error:
            self.run_command()
        message = str(error.value)
        assert "cross-league account X" in message
        assert "league b" in message
        assert self.active(self.account_x)
        assert self.mode(self.w.a, "team-accounts") == OFF

    def test_the_flag_retires_it_anyway(self):
        self.run_command("--allow-cross-league")
        assert not self.active(self.account_x)

    def test_the_dry_run_marks_it(self):
        out = self.run_command("--dry-run")
        assert "cross-league: also in league b" in out
        assert self.active(self.account_x)
