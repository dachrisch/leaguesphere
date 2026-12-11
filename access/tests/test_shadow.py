"""The shadow comparator (R2-5): what *shadow* logs, counts and classifies."""

import logging
from io import StringIO
from unittest import mock

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.core.signals import request_finished
from django.db import close_old_connections
from django.test import SimpleTestCase, TestCase

from access import actions as catalogue
from access import policy, shadow
from access.management.commands import report_authz_disagreements as report
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON, SHADOW, Actor, decide
from core.authz import port


class ShadowBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    def setUp(self):
        shadow.flush()  # nothing left over from another test in this thread
        set_rollout(league="all", area="all", mode=SHADOW)

    def warnings(self, call):
        with self.assertLogs("authz.shadow", "WARNING") as logs:
            call()
        return [r.getMessage() for r in logs.records if r.levelno == logging.WARNING]

    def counted(self):
        with self.assertLogs("authz.shadow", "INFO") as logs:
            shadow.flush()
        return [r.getMessage() for r in logs.records]


class TestRecorder(ShadowBase):
    def test_install_registers_the_recorder(self):
        assert port._shadow is shadow.record

    def test_an_agreement_is_counted_never_logged(self):
        w = self.w
        sa = w.user_with("sa", preset="SYSTEM_ADMIN")
        with self.assertNumQueries(2):  # the rollout rows and the grants, once
            with self.assertNoLogs("authz.shadow", "WARNING"):
                assert decide(sa, "game.score", w.g1, legacy=lambda: True) is True
                assert decide(sa, "game.score", w.g2, legacy=lambda: True) is True
        assert self.counted() == [
            "authz shadow decisions league=* area=scoring n=2",
            f"authz shadow decisions league={w.a.pk} area=scoring n=2",
        ]
        with self.assertNoLogs("authz.shadow", "INFO"):
            shadow.flush()  # reset after a flush

    def test_a_widening_names_its_rule_and_logs_ids_only(self):
        w = self.w
        sa = w.user_with("sa", preset="SYSTEM_ADMIN")
        with self.assertNumQueries(2):  # classifying costs nothing extra
            lines = self.warnings(
                lambda: decide(sa, "gameday.edit", w.gd, legacy=lambda: False)
            )
        assert lines == [
            "authz shadow disagreement kind=widening intended=- rule=sys:SYSTEM_ADMIN"
            f" league={w.a.pk} area=gamedays action=gameday.edit legacy=False new=True"
            f" user={sa.user_id} official=- obj=Gameday:{w.gd.pk}"
        ]
        assert "sa" not in lines[0].split("user=")[0].split()  # no username

    def test_the_outcome_stays_legacy(self):
        w = self.w
        sa = w.user_with("sa", preset="SYSTEM_ADMIN")
        nobody = w.fresh(Actor(user=User.objects.create_user("nobody")))
        with self.assertNumQueries(4):  # rows + grants, per actor
            with self.assertLogs("authz.shadow", "WARNING"):
                assert decide(sa, "gameday.edit", w.gd, legacy=lambda: False) is False
                assert decide(nobody, "gameday.edit", w.gd, legacy=lambda: True) is True

    def test_a_narrowing_has_no_rule(self):
        w = self.w
        nobody = Actor(user=User.objects.create_user("nobody"))
        with self.assertNumQueries(2):
            lines = self.warnings(
                lambda: decide(nobody, "game.score", w.g1, legacy=lambda: True)
            )
        assert "kind=narrowing intended=- rule=-" in lines[0]
        assert f"user={nobody.user_id} official=- obj=Gameinfo:{w.g1.pk}" in lines[0]

    def test_intended_widenings_are_tagged(self):
        w = self.w
        tm = w.user_with("tm", preset="TEAM_MANAGER", team=w.x)
        sk = w.user_with("sk", preset="SCOREKEEPER", team=w.x)
        la = w.user_with("la", preset="LEAGUE_ADMIN", league=w.a)
        oc = w.user_with("oc", preset="OFFICIALS_COORDINATOR")
        author = Actor(user=w.author)
        w.signup(w.gd)
        referee = Actor(official_id=w.official.pk)
        cases = [
            (tm, "game.score", w.g1, "team:TEAM_MANAGER", "UP-TM"),
            (sk, "game.score", w.g1, "team:SCOREKEEPER", "UP-TM"),
            (tm, "passcheck.run", w.g1, "team:passcheck", "D35"),
            (la, "gameday.edit", w.gd, "league:LEAGUE_ADMIN", "D7-author"),
            (oc, "officials.manage", None, "sys:OFFICIALS_COORDINATOR", "D38"),
            (author, "gameday.edit", w.draft, "author", "D36"),
            (referee, "game.score", w.g1, "referee", "D30"),
        ]
        # per actor: the rollout rows and its grants (none for the referee, who needs the signup)
        with self.assertNumQueries(12):
            for actor, action, obj, rule, why in cases:
                lines = self.warnings(
                    lambda: decide(actor, action, obj, legacy=lambda: False)
                )
                assert f"intended={why} rule={rule}" in lines[0], (rule, lines)

    def test_a_single_action_grant_is_unintended(self):
        w = self.w
        one = w.user_with("one", action="game.score", league=w.a)
        with self.assertNumQueries(2):
            lines = self.warnings(
                lambda: decide(one, "game.score", w.g1, legacy=lambda: False)
            )
        assert "intended=- rule=league:game.score" in lines[0]

    def test_a_platform_area_counts_under_sys(self):
        oc = self.w.user_with("oc", preset="OFFICIALS_COORDINATOR")
        with self.assertNumQueries(2):
            decide(oc, "officials.manage", None, legacy=lambda: True)
        assert self.counted() == [
            "authz shadow decisions league=* area=officials-dept n=1",
            "authz shadow decisions league=sys area=officials-dept n=1",
        ]

    def test_a_team_counts_in_each_current_league_and_once_for_the_floor(self):
        w = self.w
        from gamedays.models import SeasonLeagueTeam

        SeasonLeagueTeam.objects.get(league=w.b).teams.add(w.x)
        sa = w.user_with("sa", preset="SYSTEM_ADMIN")
        with self.assertNumQueries(3):  # rows, current leagues, grants
            decide(sa, "roster.read", w.x, legacy=lambda: True)
        assert self.counted() == [
            "authz shadow decisions league=* area=rosters n=1",
            f"authz shadow decisions league={w.a.pk} area=rosters n=1",
            f"authz shadow decisions league={w.b.pk} area=rosters n=1",
        ]

    def test_lines_come_in_number_order_across_a_digit_width(self):
        counts = shadow._counts()
        for key in ("100", "99", shadow.ALL_LEAGUES, "-", "sys", "7"):
            counts[(key, "rosters")] += 1
        counts[("100", "gamedays")] += 1
        with self.assertLogs("authz.shadow", "INFO") as logs:
            shadow.flush()
        assert [line.split("decisions ")[1] for line in logs.output] == [
            "league=100 area=gamedays n=1",
            "league=* area=rosters n=1",
            "league=sys area=rosters n=1",
            "league=7 area=rosters n=1",
            "league=99 area=rosters n=1",
            "league=100 area=rosters n=1",
            "league=- area=rosters n=1",
        ]

    def test_the_end_of_a_request_flushes_the_counts(self):
        w = self.w
        sa = w.user_with("sa", preset="SYSTEM_ADMIN")
        with self.assertNumQueries(2):
            decide(sa, "game.score", w.g1, legacy=lambda: True)
        # Django's close_old_connections also listens: it would close the test
        # connection on MariaDB (the test client disconnects it the same way)
        request_finished.disconnect(close_old_connections)
        try:
            with self.assertLogs("authz.shadow", "INFO") as logs:
                request_finished.send(sender=self.__class__)
        finally:
            request_finished.connect(close_old_connections)
        assert logs.output == [
            "INFO:authz.shadow:authz shadow decisions league=* area=scoring n=1",
            f"INFO:authz.shadow:authz shadow decisions league={w.a.pk} area=scoring n=1",
        ]

    def test_off_records_nothing(self):
        w = self.w
        set_rollout(league="all", area="all", mode="off")
        sa = w.user_with("sa", preset="SYSTEM_ADMIN")
        with self.assertNumQueries(1):  # the rollout rows only
            assert decide(sa, "game.score", w.g1, legacy=lambda: False) is False
        with self.assertNoLogs("authz.shadow", "INFO"):
            shadow.flush()


class TestMatchedRuleFollowsCan(ShadowBase):
    """``matched_rule`` must allow exactly where ``can()`` does."""

    # query-assertion-exempt: equivalence sweep over a matrix; the budget of one decision is asserted in TestRecorder
    def test_the_rule_and_can_agree_over_the_matrix(self):
        w = self.w
        w.signup(w.gd)
        actors = [
            Actor(),
            Actor(user=w.author),
            Actor(official_id=w.official.pk),
            w.user_with("sa", preset="SYSTEM_ADMIN"),
            w.user_with("la", preset="LEAGUE_ADMIN", league=w.a),
            w.user_with("tm", preset="TEAM_MANAGER", team=w.x),
            w.user_with("sk", preset="SCOREKEEPER", team=w.y),
            w.user_with("oc", preset="OFFICIALS_COORDINATOR"),
            w.user_with("one", action="roster.edit", team=w.z),
        ]
        finished = w.finish(w.g2)
        objects = [None, w.gd, w.draft, w.gd_b, w.g1, finished, w.g_b, w.x, w.z, w.a]
        for actor in actors:
            for action in catalogue.ACTIONS:
                for obj in objects:
                    allowed = policy.can(actor, action, obj)
                    rule = shadow.matched_rule(actor, action, obj)
                    assert allowed == (rule is not None), (actor, action, obj, rule)


class TestRecorderSafety(SimpleTestCase):
    def setUp(self):
        saved = (port._can, port._rollout, port._shadow)
        self.addCleanup(lambda: setattr(port, "_can", saved[0]))
        self.addCleanup(lambda: setattr(port, "_rollout", saved[1]))
        self.addCleanup(lambda: setattr(port, "_shadow", saved[2]))
        port._can = lambda *a: True
        port._rollout = lambda *a: SHADOW

    def test_a_failing_recorder_never_breaks_the_request(self):
        def boom(*a):
            raise RuntimeError("recorder bug")

        port._shadow = boom
        with self.assertLogs("authz.shadow", "ERROR") as logs:
            assert decide(Actor(), "x", None, legacy=lambda: False) is False
        assert "recorder failed" in logs.output[0]

    def test_the_recorder_gets_both_answers(self):
        seen = []
        port._shadow = lambda *a: seen.append(a)
        actor = Actor()
        assert decide(actor, "x", "obj", 3, legacy=lambda: False) is False
        assert seen == [(actor, "x", "obj", 3, False, True)]


class TestLoggingConfig(SimpleTestCase):
    def test_an_info_line_reaches_a_handler_with_the_real_settings(self):
        logger = logging.getLogger("authz.shadow")
        assert logger.isEnabledFor(logging.INFO)
        handlers = logging.getLogger("authz").handlers
        assert handlers
        with mock.patch.object(handlers[0], "emit") as emit:
            logger.info(shadow.DECISIONS + " league=1 area=scoring n=1")
        assert emit.call_count == 1

    def test_demo_keeps_the_authz_logger(self):
        import ast
        from pathlib import Path

        import league_manager.settings as pkg

        source = Path(pkg.__file__).with_name("demo.py").read_text(encoding="utf-8")
        for node in ast.parse(source).body:
            if isinstance(node, ast.Assign) and node.targets[0].id == "LOGGING":
                logging_dict = ast.literal_eval(node.value)
        assert logging_dict["loggers"]["authz"]["level"] == "INFO"


# --- report_authz_disagreements ----------------------------------------------

WEEKEND = [
    # per-league lines are visibility only: 60 + 60 here, but 100 decisions
    "2030-05-04T10:00 web INFO authz shadow decisions league=1 area=gamedays n=60",
    "2030-05-04T10:00 web INFO authz shadow decisions league=2 area=gamedays n=60",
    "2030-05-04T10:00 web INFO authz shadow decisions league=* area=gamedays n=60",
    "2030-05-04T10:00 web INFO authz shadow decisions league=* area=gamedays n=40",
    "INFO:authz.shadow:authz shadow decisions league=* area=scoring n=150",
    "authz shadow decisions league=1 area=rosters n=99",
    "authz shadow decisions league=* area=rosters n=99",
    "authz shadow decisions league=* area=officials-dept n=3",
    "authz shadow decisions league=* area=scoring n=oops",
    "unrelated line",
    "authz shadow disagreement kind=widening intended=D30 rule=referee league=1"
    " area=scoring action=game.score legacy=False new=True user=- official=4"
    " obj=Gameinfo:9",
    "authz shadow disagreement kind=narrowing intended=- rule=- league=1"
    " area=scoring action=game.score legacy=True new=False user=7 official=-"
    " obj=Gameinfo:9",
    "authz shadow disagreement truncated",
]


class TestReport(SimpleTestCase):
    def run_report(self, lines, *args):
        out = StringIO()
        with mock.patch("sys.stdin", StringIO("\n".join(lines))):
            call_command("report_authz_disagreements", "-", *args, stdout=out)
        return out.getvalue()

    def row(self, output, area):
        return next(l for l in output.splitlines() if l.startswith(area + " ")).split()

    def test_areas_against_their_floor(self):
        out = self.run_report(WEEKEND)
        assert self.row(out, "gamedays")[1:4] == ["100", "100", "ok"]
        assert self.row(out, "scoring")[1:] == ["150", "100", "ok", "0", "1", "1"]
        assert self.row(out, "rosters")[1:5] == ["99", "100", "not", "exercised"]
        assert self.row(out, "officials")[1:5] == ["0", "100", "not", "exercised"]
        assert self.row(out, "officials-dept")[1:4] == ["3", "1", "ok"]
        assert "people" not in out
        assert "unintended widenings" not in out

    def test_strict_exits_2_when_a_floored_area_is_not_exercised(self):
        with pytest.raises(SystemExit) as exit_:
            self.run_report(WEEKEND, "--strict")
        assert exit_.value.code == 2
        full = WEEKEND + [
            "authz shadow decisions league=* area=rosters n=1",
            "authz shadow decisions league=* area=officials n=100",
        ]
        self.run_report(full, "--strict")  # every floor met: exits 0

    def test_a_floor_can_be_overridden(self):
        out = self.run_report(WEEKEND, "--floor", "rosters=50")
        assert self.row(out, "rosters")[1:4] == ["99", "50", "ok"]

    def test_a_bad_floor_is_refused(self):
        for bad in ("people=3", "rosters=x", "rosters"):
            with pytest.raises(CommandError):
                self.run_report(WEEKEND, "--floor", bad)

    def test_an_unintended_widening_fails(self):
        line = (
            "authz shadow disagreement kind=widening intended=- rule=sys:SYSTEM_ADMIN"
            " league=1 area=gamedays action=gameday.edit legacy=False new=True"
            " user=3 official=- obj=Gameday:2"
        )
        out = StringIO()
        with mock.patch("sys.stdin", StringIO("\n".join(WEEKEND + [line]))):
            with pytest.raises(SystemExit) as stop:
                # the log alone; the seed provenance is tested in test_seed_roles
                call_command("report_authz_disagreements", "-", "--no-db", stdout=out)
        assert stop.value.code == 1
        assert self.row(out.getvalue(), "gamedays")[3] == "FAIL"
        assert "gamedays gameday.edit sys:SYSTEM_ADMIN: 1" in out.getvalue()

    def test_reads_files(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "weekend.log"
            log.write_text("\n".join(WEEKEND), encoding="utf-8")
            out = StringIO()
            call_command("report_authz_disagreements", str(log), stdout=out)
            assert self.row(out.getvalue(), "scoring")[1] == "150"
            with pytest.raises(CommandError):
                call_command(
                    "report_authz_disagreements", str(Path(tmp) / "missing.log")
                )

    def test_parse_skips_noise(self):
        decisions, disagreements = report.parse(WEEKEND)
        assert decisions["scoring"] == 150
        assert len(disagreements) == 2


class TestLiveAreas(ShadowBase):
    """The *off* fast path of ``rollout_mode_for`` (R2-5, refining R1-8)."""

    def setUp(self):
        shadow.flush()  # every area stays off unless a test switches it

    def test_off_costs_the_rows_query_only(self):
        from gamedays.models import Team

        team = Team.objects.get(pk=self.w.x.pk)
        actor = Actor()
        with self.assertNumQueries(1):  # no current-leagues lookup for the team
            assert decide(actor, "roster.read", team, legacy=lambda: True) is True

    def test_a_switch_takes_effect_on_the_next_request(self):
        from access.service.rollout import live_areas

        first = Actor()
        with self.assertNumQueries(1):
            assert live_areas(first) == frozenset()
        set_rollout(league=self.w.a, area="scoring", mode=SHADOW)
        with self.assertNumQueries(0):
            assert live_areas(first) == frozenset()  # cached for this request
        with self.assertNumQueries(1):
            assert live_areas(Actor()) == frozenset({"scoring"})

    def test_platform_rows_count(self):
        from access.service.rollout import live_areas

        set_rollout(league="platform", area="misc", mode=SHADOW)
        with self.assertNumQueries(1):
            assert live_areas(Actor()) == frozenset({"misc"})

    def test_a_failing_lookup_still_fails_open(self):
        with mock.patch(
            "access.service.rollout.modes_for", side_effect=RuntimeError("db gone")
        ):
            with self.assertNumQueries(0):
                with self.assertLogs("authz.shadow", "ERROR") as logs:
                    assert decide(Actor(), "game.score", self.w.g1, legacy=lambda: True)
        assert "rollout lookup failed" in logs.output[0]

    def test_shadow_and_on_keep_their_budget(self):
        set_rollout(league=self.w.a, area="scoring", mode=SHADOW)
        sa = self.w.user_with("sa", preset="SYSTEM_ADMIN")
        with self.assertNumQueries(2):  # rows + grants
            decide(sa, "game.score", self.w.g1, legacy=lambda: True)
        set_rollout(league=self.w.a, area="scoring", mode=ON)
        with self.assertNumQueries(2):
            decide(self.w.fresh(sa), "game.score", self.w.g1, legacy=lambda: True)
