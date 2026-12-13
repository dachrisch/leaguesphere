"""Seasons and league membership per league (R3-3).

The season table is global (``platform.configure``); a league's membership in
a season (``SeasonLeagueTeam``) is ``league.configure`` on that league, with
the D31 guards: a team whose current league (D32) is another league needs
``team.manage`` on it, a team never assigned is free, and taking teams out of
the current or a past season needs ``platform.configure``. With every area
*off*, ``is_staff`` decides as before.

Full requests run every middleware, whose reads differ by database; the
budget of the per-league decision is asserted in ``TestBudget``.
"""

from http import HTTPStatus

from django.contrib.auth.models import User
from unittest import skipUnless

from django.db import DEFAULT_DB_ALIAS, connection, connections, transaction
from django.test import RequestFactory, TestCase, TransactionTestCase
from django.urls import reverse

from access.models import SYSTEM, AuditEvent, Grant
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON
from gamedays.constants import (
    LEAGUE_SEASON_CREATE,
    LEAGUE_SEASON_LEAGUE_ASSIGN,
    LEAGUE_SEASON_LEAGUE_COPY,
    LEAGUE_SEASON_LEAGUE_SETUP,
    LEAGUE_SEASON_LIST,
    LEAGUE_SEASON_UPDATE,
)
from gamedays.models import League, Season, SeasonLeagueTeam, Team
from gamedays.season_rollover_views import (
    SeasonLeagueTeamAssignView,
    SeasonLeagueTeamSetupView,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


class SetupBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.la = cls.w.user_with("la", preset="LEAGUE_ADMIN", league=cls.w.a).user
        cls.la_b = cls.w.user_with("lab", preset="LEAGUE_ADMIN", league=cls.w.b).user
        cls.sa = cls.w.user_with("sa", preset="SYSTEM_ADMIN").user
        cls.staff = User.objects.create_user("staff", is_staff=True)
        cls.plain = User.objects.create_user("plain")
        cls.fresh_team = Team.objects.create(name="N", description="N", location="x")

    def setUp(self):
        pin_request_path_caches()

    def on(self):
        set_rollout(league="all", area="gamedays", mode=ON)
        # R4-6: the admin area cannot be switched on with only one system admin
        second, _ = User.objects.get_or_create(username="sa2")
        Grant.objects.grant(second, preset="SYSTEM_ADMIN", by=SYSTEM)
        set_rollout(league="platform", area="admin", mode=ON)

    def as_user(self, user):
        self.client.force_login(user)
        return self.client

    def assign(self, user, league, teams, season=None):
        url = reverse(
            LEAGUE_SEASON_LEAGUE_ASSIGN,
            args=[(season or self.w.season).pk, league.pk],
        )
        return self.as_user(user).post(url, {"teams": [t.pk for t in teams]})

    def teams_of(self, league, season=None):
        row = SeasonLeagueTeam.objects.get(
            season=season or self.w.season, league=league
        )
        return set(row.teams.all())


class TestPages(SetupBase):
    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_off_the_pages_stay_staff_only(self):
        url = reverse(LEAGUE_SEASON_LIST)
        assert self.as_user(self.staff).get(url).status_code == HTTPStatus.OK
        assert self.as_user(self.la).get(url).status_code == HTTPStatus.FORBIDDEN
        self.client.logout()
        assert self.client.get(url).status_code == HTTPStatus.FOUND

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_on_a_league_admin_sees_the_seasons_with_their_leagues_counts(self):
        self.on()
        response = self.as_user(self.la).get(reverse(LEAGUE_SEASON_LIST))
        assert response.status_code == HTTPStatus.OK
        [season] = response.context["seasons"]
        assert (season.league_count, season.team_count) == (1, 2)  # A: X and Y
        assert season.gameday_count == 3  # A's gamedays only
        response = self.as_user(self.sa).get(reverse(LEAGUE_SEASON_LIST))
        [season] = response.context["seasons"]
        assert (season.league_count, season.team_count) == (2, 3)
        url = reverse(LEAGUE_SEASON_LIST)
        assert self.as_user(self.plain).get(url).status_code == HTTPStatus.FORBIDDEN

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_on_the_setup_lists_only_the_league_admins_leagues(self):
        self.on()
        url = reverse(LEAGUE_SEASON_LEAGUE_SETUP, args=[self.w.season.pk])
        response = self.as_user(self.la).get(url)
        assert [row["league"] for row in response.context["rows"]] == [self.w.a]

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_season_create_is_the_system_admins(self):
        self.on()
        url = reverse(LEAGUE_SEASON_CREATE)
        data = {"name": "2031"}
        assert self.as_user(self.la).post(url, data).status_code == HTTPStatus.FORBIDDEN
        assert not Season.objects.filter(name="2031").exists()
        assert self.as_user(self.sa).post(url, data).status_code == HTTPStatus.FOUND
        assert Season.objects.filter(name="2031").exists()


class TestSeasonPagesOn(SetupBase):
    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_renaming_a_season_is_the_system_admins(self):
        self.on()
        url = reverse(LEAGUE_SEASON_UPDATE, args=[self.w.season.pk])
        data = {"name": "2030b"}
        assert self.as_user(self.la).post(url, data).status_code == 403
        assert Season.objects.get(pk=self.w.season.pk).name == "2030"
        assert self.as_user(self.sa).post(url, data).status_code == 302
        assert Season.objects.get(pk=self.w.season.pk).name == "2030b"

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_team_manager_has_no_season_page(self):
        self.on()
        tm = self.w.user_with("tm", preset="TEAM_MANAGER", team=self.w.x).user
        for url in (
            reverse(LEAGUE_SEASON_LIST),
            reverse(LEAGUE_SEASON_LEAGUE_SETUP, args=[self.w.season.pk]),
        ):
            assert self.as_user(tm).get(url).status_code == HTTPStatus.FORBIDDEN

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_every_season_is_listed_with_the_counts_of_the_admins_leagues(self):
        self.on()
        other = Season.objects.create(name="2029")
        SeasonLeagueTeam.objects.create(season=other, league=self.w.b).teams.add(
            self.w.z
        )
        seasons = (
            self.as_user(self.la).get(reverse(LEAGUE_SEASON_LIST)).context["seasons"]
        )
        counts = {s.name: (s.league_count, s.team_count) for s in seasons}
        assert counts == {"2030": (1, 2), "2029": (0, 0)}


class TestAssign(SetupBase):
    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_off_staff_assign_anything_as_before(self):
        response = self.assign(self.staff, self.w.a, [self.w.y, self.w.z])
        assert response.status_code == HTTPStatus.FOUND
        assert self.teams_of(self.w.a) == {self.w.y, self.w.z}
        assert self.assign(self.la, self.w.a, []).status_code == HTTPStatus.FORBIDDEN

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_league_admin_cannot_pull_another_leagues_team_in(self):
        self.on()
        before = self.teams_of(self.w.a)
        teams = [self.w.x, self.w.y, self.w.z]
        assert self.assign(self.la, self.w.a, teams).status_code == 403
        assert self.teams_of(self.w.a) == before  # DB unchanged
        # nor another league's row at all
        assert self.assign(self.la, self.w.b, [self.w.z]).status_code == 403

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_that_teams_league_admin_or_a_system_admin_may(self):
        self.on()
        Grant.objects.grant(
            self.la_b, preset="LEAGUE_ADMIN", league=self.w.a, by=SYSTEM
        )
        teams = [self.w.x, self.w.y, self.w.z]
        assert self.assign(self.la_b, self.w.a, teams).status_code == HTTPStatus.FOUND
        assert self.teams_of(self.w.a) == set(teams)

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_never_assigned_team_is_free(self):
        self.on()
        teams = [self.w.x, self.w.y, self.fresh_team]
        assert self.assign(self.la, self.w.a, teams).status_code == HTTPStatus.FOUND
        assert self.fresh_team in self.teams_of(self.w.a)

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_league_admin_takes_out_a_team_that_has_not_played(self):
        self.on()
        row = SeasonLeagueTeam.objects.get(season=self.w.season, league=self.w.a)
        row.teams.add(self.fresh_team)  # copied in, withdrew before a game
        assert self.assign(self.la, self.w.a, [self.w.x, self.w.y]).status_code == 302
        assert self.teams_of(self.w.a) == {self.w.x, self.w.y}

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_emptying_a_row_is_the_system_admins(self):
        self.on()
        assert self.assign(self.la, self.w.a, []).status_code == 403
        assert self.teams_of(self.w.a) == {self.w.x, self.w.y}
        assert self.assign(self.sa, self.w.a, []).status_code == 302
        assert self.teams_of(self.w.a) == set()

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_taking_out_a_team_that_has_played_is_the_system_admins(self):
        self.on()
        # Y plays and officiates on A's gameday
        assert self.assign(self.la, self.w.a, [self.w.x]).status_code == 403
        assert self.teams_of(self.w.a) == {self.w.x, self.w.y}
        assert self.assign(self.sa, self.w.a, [self.w.x]).status_code == 302
        assert self.teams_of(self.w.a) == {self.w.x}

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_an_empty_selection_never_creates_a_row(self):
        self.on()
        new = Season.objects.create(name="2031")
        assert self.assign(self.la, self.w.a, [], season=new).status_code == 403
        assert not SeasonLeagueTeam.objects.filter(season=new).exists()

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_system_admin_creates_a_row_in_the_audited_transaction(self):
        self.on()
        new = Season.objects.create(name="2031")
        teams = [self.w.x]
        assert self.assign(self.sa, self.w.a, teams, season=new).status_code == 302
        assert self.teams_of(self.w.a, new) == {self.w.x}
        assert AuditEvent.objects.count() == 1

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_system_admin_assignment_is_audited(self):
        self.on()
        teams = [self.w.x, self.w.y, self.fresh_team]
        assert self.assign(self.sa, self.w.a, teams).status_code == HTTPStatus.FOUND
        row = AuditEvent.objects.get()
        assert (row.action, row.scope_key) == (
            "league.configure",
            f"league:{self.w.a.pk}",
        )


class TestMixedRollout(SetupBase):
    """A guard follows its own switch: while it is off, ``is_staff`` decides."""

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_team_of_a_league_that_is_off_needs_staff(self):
        set_rollout(league=self.w.a, area="gamedays", mode=ON)  # B stays off
        teams = [self.w.x, self.w.y, self.w.z]
        assert self.assign(self.la, self.w.a, teams).status_code == 403
        assert self.teams_of(self.w.a) == {self.w.x, self.w.y}

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_shrinking_a_row_while_admin_is_off_needs_staff(self):
        set_rollout(league=self.w.a, area="gamedays", mode=ON)  # admin stays off
        assert self.assign(self.la, self.w.a, [self.w.x]).status_code == 403
        assert self.teams_of(self.w.a) == {self.w.x, self.w.y}

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_another_leagues_url_is_refused_before_the_form(self):
        self.on()
        url = reverse(LEAGUE_SEASON_LEAGUE_ASSIGN, args=[self.w.season.pk, self.w.b.pk])
        response = self.as_user(self.la).post(url, {"teams": ["not-a-team"]})
        assert response.status_code == HTTPStatus.FORBIDDEN


class TestCopy(SetupBase):
    def copy(self, user, target):
        url = reverse(LEAGUE_SEASON_LEAGUE_COPY, args=[target.pk])
        return self.as_user(user).post(url, {"from_season": self.w.season.pk})

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_league_admins_copy_touches_only_their_league(self):
        self.on()
        target = Season.objects.create(name="2031")
        assert self.copy(self.la, target).status_code == HTTPStatus.FOUND
        rows = SeasonLeagueTeam.objects.filter(season=target)
        assert [row.league for row in rows] == [self.w.a]

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_copy_cannot_bring_another_leagues_team_along(self):
        self.on()
        old = Season.objects.create(name="2020")
        SeasonLeagueTeam.objects.create(season=old, league=self.w.a).teams.add(
            self.w.z  # Z played in A once; its current league is B
        )
        target = Season.objects.create(name="2031")
        url = reverse(LEAGUE_SEASON_LEAGUE_COPY, args=[target.pk])
        response = self.as_user(self.la).post(url, {"from_season": old.pk})
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert not SeasonLeagueTeam.objects.filter(season=target).exists()

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_copy_that_writes_nothing_is_not_refused(self):
        self.on()
        old = Season.objects.create(name="2020")
        SeasonLeagueTeam.objects.create(season=old, league=self.w.a).teams.add(self.w.z)
        target = Season.objects.create(name="2031")
        SeasonLeagueTeam.objects.create(season=target, league=self.w.a)  # exists
        url = reverse(LEAGUE_SEASON_LEAGUE_COPY, args=[target.pk])
        response = self.as_user(self.la).post(url, {"from_season": old.pk})
        assert response.status_code == HTTPStatus.FOUND
        assert self.teams_of(self.w.a, target) == set()  # skipped, untouched

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_mixed_rollout_copy_ignores_is_staff_in_an_on_league(self):
        set_rollout(league=self.w.b, area="gamedays", mode=ON)  # A off, admin off
        target = Season.objects.create(name="2031")
        assert self.copy(self.staff, target).status_code == HTTPStatus.FOUND
        leagues = {row.league for row in SeasonLeagueTeam.objects.filter(season=target)}
        assert leagues == {self.w.a}  # B is on: a grant-less staff user stays out

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_the_whole_season_copy_is_the_system_admins(self):
        self.on()
        target = Season.objects.create(name="2031")
        assert self.copy(self.sa, target).status_code == HTTPStatus.FOUND
        leagues = {row.league for row in SeasonLeagueTeam.objects.filter(season=target)}
        assert leagues == {self.w.a, self.w.b}
        # a second copy creates nothing, so it records nothing more
        assert self.copy(self.sa, target).status_code == HTTPStatus.FOUND
        assert set(AuditEvent.objects.values_list("scope_key", flat=True)) == {
            f"league:{self.w.a.pk}",
            f"league:{self.w.b.pk}",
        }

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_off_staff_copy_every_league(self):
        target = Season.objects.create(name="2031")
        assert self.copy(self.staff, target).status_code == HTTPStatus.FOUND
        assert SeasonLeagueTeam.objects.filter(season=target).count() == 2
        assert not AuditEvent.objects.exists()


class TestBudget(SetupBase):
    def assign_view(self, user):
        view = SeasonLeagueTeamAssignView()
        request = RequestFactory().post("/")
        request.user = user
        view.setup(request, pk=self.w.season.pk, league_pk=self.w.a.pk)
        return view

    def view(self, user):
        view = SeasonLeagueTeamSetupView()
        request = RequestFactory().get("/")
        request.user = user
        view.setup(request, pk=self.w.season.pk)
        return view

    def test_off_every_league_is_decided_for_the_leagues_and_the_rows(self):
        view = self.view(self.staff)
        with self.assertNumQueries(2):  # the leagues, the rollout rows
            assert view.configurable_leagues == [self.w.a, self.w.b]
            assert view.configures_every_league

    def test_on_the_kernel_adds_the_grants_once(self):
        self.on()
        view = self.view(self.la)
        with self.assertNumQueries(3):  # leagues, rows, grants
            assert view.configurable_leagues == [self.w.a]
            assert not view.configures_every_league

    def test_taking_out_an_unplayed_team_costs_the_held_and_played_reads(self):
        self.on()
        SeasonLeagueTeam.objects.get(season=self.w.season, league=self.w.a).teams.add(
            self.fresh_team
        )
        view = self.assign_view(self.la)
        # the row's teams, the rollout rows, the played check; no grants: the
        # kept teams are this league's, decided by the page
        with self.assertNumQueries(3):
            assert view.d31_allows(self.w.season, self.w.a, [self.w.x, self.w.y])
        view = self.assign_view(self.la)
        # a played team out: the grants decide platform.configure
        with self.assertNumQueries(4):
            assert not view.d31_allows(self.w.season, self.w.a, [self.w.x])

    def test_no_league_at_all_falls_back_to_the_legacy_rule(self):
        view = self.view(self.staff)
        view.all_leagues = []
        with self.assertNumQueries(1):  # the rollout rows
            assert view.may_configure(None)


@skipUnless(connection.vendor == "mysql", "needs a second connection writing")
class AuditedAssignRaceTest(TransactionTestCase):
    """The audited assign reads back a row a double click committed after its
    transaction's snapshot, without a gap lock (C-51)."""

    def test_the_row_committed_meanwhile_is_read_back(self):
        season = Season.objects.create(name="2030")
        league = League.objects.create(name="A")
        Team.objects.create(name="X", description="X", location="x")
        committed = []

        def other_request_commits():
            other = connections.create_connection(DEFAULT_DB_ALIAS)
            table = other.ops.quote_name(SeasonLeagueTeam._meta.db_table)
            try:
                with other.cursor() as cursor:
                    cursor.execute(
                        f"INSERT INTO {table} (season_id, league_id) VALUES (%s, %s)",
                        [season.pk, league.pk],
                    )
                    committed.append(cursor.lastrowid)
            finally:
                other.close()

        with transaction.atomic():
            # the snapshot is taken, then the other request commits
            assert not SeasonLeagueTeam.objects.filter(season=season).exists()
            other_request_commits()
            # savepoint, refused insert, rollback to and release of it, the
            # locking read of the committed row
            with self.assertNumQueries(5):
                row = SeasonLeagueTeamAssignView.row_in_transaction(season, league)
        assert row.pk == committed[0]
