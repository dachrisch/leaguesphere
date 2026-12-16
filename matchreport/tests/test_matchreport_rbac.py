"""Match reports through ``matchreport.read`` (R3-9).

With the platform ``misc`` switch *on*, a league admin reads the reports of
their own leagues (the lists show only those), a ``SYSTEM_ADMIN`` every
league's; staff without a grant read none. *Off* and *shadow* keep today's
rule: staff only, every league.
"""

import csv
import io
from http import HTTPStatus

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON, SHADOW
from gamedays.models import Gameday, Team
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from matchreport.constants import (
    MATCHREPORT_GAMEDAY_DETAIL,
    MATCHREPORT_GAMEDAY_LIST_AND_YEAR,
    MATCHREPORT_GAMEDAY_LIST_CSV_DOWNLOAD,
    MATCHREPORT_GAMEDAY_PASSCHECK_DOWNLOAD,
)
from passcheck.models import PasscheckVerification

DENIED = "Du hast keine Berechtigung, diese Daten zu sehen."


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = w = World()
        cls.la = w.user_with("la", preset="LEAGUE_ADMIN", league=w.a).user
        cls.sa = w.user_with("sa", preset="SYSTEM_ADMIN").user
        cls.tm = w.user_with("tm", preset="TEAM_MANAGER", team=w.x).user
        cls.staff = User.objects.create_user("staff", is_staff=True)

    def setUp(self):
        pin_request_path_caches()

    def on(self, mode=ON):
        set_rollout(league="platform", area="misc", mode=mode)
        pin_request_path_caches()

    def as_(self, user):
        self.client.force_login(user)
        pin_request_path_caches()
        return self.client

    def detail(self, gameday):
        return reverse(MATCHREPORT_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk})

    def listing(self):
        return reverse(MATCHREPORT_GAMEDAY_LIST_AND_YEAR, kwargs={"season": 2030})


class TestOff(Base):
    def test_staff_only_as_before(self):
        client = self.as_(self.la)
        with self.assertNumQueries(4):
            response = client.get(self.detail(self.w.gd))
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert self.as_(self.staff).get(self.detail(self.w.gd)).status_code == 200

    def test_shadow_keeps_the_legacy_answer(self):
        self.on(SHADOW)
        client = self.as_(self.la)
        with self.assertNumQueries(5):
            with self.assertLogs("authz.shadow", "WARNING") as logs:
                response = client.get(self.listing())
        assert response.status_code == HTTPStatus.FORBIDDEN
        # one comparison per league the admin would see, each classified as
        # the intended league-admin widening (R43 gate), not an unmatched one
        (line,) = logs.output
        assert "kind=widening intended=D7-author rule=league:LEAGUE_ADMIN" in line
        assert "action=matchreport.read" in line

    def test_shadow_compares_once_per_league_of_the_list(self):
        from core.authz import Scopes
        from matchreport.authz import compared_leagues

        a, b = self.w.a.pk, self.w.b.pk
        both = Scopes(league_ids=frozenset({b, a}))
        with self.assertNumQueries(0):
            assert compared_leagues(both, None) == [a, b]
            assert compared_leagues(both, a) == [a]
            assert compared_leagues(Scopes(league_ids=frozenset({b})), a) == [a]
            assert compared_leagues(Scopes(platform=True), None) == [None]
            assert compared_leagues(Scopes(), a) == [a]

    def test_the_anonymous_go_to_the_login(self):
        self.on()
        with self.assertNumQueries(1):
            response = self.client.get(self.listing())
        assert response.status_code == HTTPStatus.FOUND
        assert "/login/" in response.url


class TestReportBody(Base):
    """A reader gets the whole report: pass checks, officials, actions."""

    def test_the_report_shows_the_pass_checks(self):
        PasscheckVerification.objects.create(
            gameday=self.w.gd,
            team=Team.objects.get(pk=self.w.x.pk),
            user=self.staff,
            official_name="Schmidt",
        )
        client = self.as_(self.staff)
        with self.assertNumQueries(16):
            response = client.get(self.detail(self.w.gd))
        assert response.status_code == HTTPStatus.OK
        assert response.context["permissions"].names
        assert [row.official_name for row in response.context["report"].passchecks] == [
            "Schmidt"
        ]
        self.assertContains(response, "<td>Schmidt</td>", html=True)


class TestSections(Base):
    """``matchreport.read`` opens the report; its pass-check and unmasked
    official sections need ``passcheck.read`` / ``officials.read_unmasked``,
    decided on the gameday by their own areas' switches."""

    def test_with_their_areas_off_the_sections_stay_closed(self):
        self.on()
        client = self.as_(self.la)
        with self.assertNumQueries(15):
            response = client.get(self.detail(self.w.gd))
        assert response.context["report"].rosters_visible is False
        assert response.context["report"].passchecks == []
        assert response.context["permissions"].names is False
        self.assertContains(response, DENIED)

    def test_with_their_areas_on_the_league_admin_reads_them(self):
        self.on()
        for area in ("rosters", "officials"):
            set_rollout(league="all", area=area, mode=ON)
        client = self.as_(self.la)
        with self.assertNumQueries(18):
            response = client.get(self.detail(self.w.gd))
        assert response.context["report"].rosters_visible is True
        assert response.context["permissions"].names is True
        self.assertNotContains(response, DENIED)


class TestOn(Base):
    def test_the_league_admin_reads_their_leagues_reports(self):
        self.on()
        client = self.as_(self.la)
        with self.assertNumQueries(15):
            response = client.get(self.detail(self.w.gd))
        assert response.status_code == HTTPStatus.OK
        assert self.as_(self.la).get(self.detail(self.w.gd_b)).status_code == 403
        assert self.as_(self.tm).get(self.detail(self.w.gd)).status_code == 403
        assert self.as_(self.staff).get(self.detail(self.w.gd)).status_code == 403

    def test_a_missing_gameday_is_a_404(self):
        self.on()
        client = self.as_(self.la)
        with self.assertNumQueries(6):
            response = client.get(reverse(MATCHREPORT_GAMEDAY_DETAIL, kwargs={"pk": 0}))
        assert response.status_code == HTTPStatus.NOT_FOUND

    def test_the_list_shows_the_admins_leagues_only(self):
        self.on()
        client = self.as_(self.la)
        with self.assertNumQueries(10):
            response = client.get(self.listing())
        assert response.status_code == HTTPStatus.OK
        shown = {row["gameday"].league_id for row in response.context["gameday_rows"]}
        assert shown == {self.w.a.pk}
        assert list(response.context["leagues"]) == ["A"]
        everything = self.as_(self.sa).get(self.listing()).context["gameday_rows"]
        assert {row["gameday"].league_id for row in everything} == {
            self.w.a.pk,
            self.w.b.pk,
        }
        assert self.as_(self.tm).get(self.listing()).status_code == 403
        assert self.as_(self.staff).get(self.listing()).status_code == 403

    def test_an_active_league_narrows_the_list(self):
        from core.authz import Scopes
        from matchreport.authz import LeagueReportsMixin

        def leagues(scopes, active):
            mixin = LeagueReportsMixin()
            mixin._report_scopes, mixin._active_league = scopes, active
            return mixin.report_league_ids()

        a, b = self.w.a.pk, self.w.b.pk
        admin = Scopes(league_ids=frozenset({a, b}))
        with self.assertNumQueries(0):
            assert leagues(admin, None) == {a, b}
            assert leagues(admin, self.w.a) == {a}
            assert leagues(Scopes(league_ids=frozenset({b})), a) == frozenset()
            assert leagues(Scopes(platform=True), b) == {b}
            assert leagues(Scopes(platform=True), None) is None
            assert leagues(None, a) is None

    def test_the_downloads_follow_the_same_rule(self):
        self.on()
        # the pass-check list is pass-check data: ``passcheck.read`` (rosters)
        set_rollout(league="all", area="rosters", mode=ON)
        csv_url = reverse(
            MATCHREPORT_GAMEDAY_LIST_CSV_DOWNLOAD, kwargs={"season": 2030}
        )
        client = self.as_(self.la)
        with self.assertNumQueries(11):
            response = client.get(csv_url)
        assert response.status_code == HTTPStatus.OK
        rows = list(
            csv.DictReader(
                io.StringIO(response.content.decode("utf-8-sig")), delimiter=";"
            )
        )
        listed = {int(row["gameday_id"]) for row in rows}
        # every row is a game of league A; B's gameday (which has games) is not
        assert listed and listed <= set(
            Gameday.objects.filter(league=self.w.a).values_list("pk", flat=True)
        )
        assert self.w.gd_b.pk not in listed
        # the system admin's CSV does list B's gameday: the narrowing is real
        everything = self.as_(self.sa).get(csv_url).content.decode("utf-8-sig")
        all_rows = csv.DictReader(io.StringIO(everything), delimiter=";")
        assert self.w.gd_b.pk in {int(row["gameday_id"]) for row in all_rows}
        own = reverse(
            MATCHREPORT_GAMEDAY_PASSCHECK_DOWNLOAD, kwargs={"pk": self.w.gd.pk}
        )
        other = reverse(
            MATCHREPORT_GAMEDAY_PASSCHECK_DOWNLOAD, kwargs={"pk": self.w.gd_b.pk}
        )
        assert self.as_(self.la).get(own).status_code == HTTPStatus.OK
        assert self.as_(self.la).get(other).status_code == HTTPStatus.FORBIDDEN
