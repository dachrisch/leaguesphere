"""Spielgemeinschaft (SG) RBAC, delegation and admin validation (#3243)."""

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from types import SimpleNamespace
from unittest.mock import patch

from access import predicates
from access.league_admin import TeamAdmin, TeamAdminForm, league_admin_site
from access.models import SYSTEM, Grant
from access.policy import DelegationError, can
from access.service import roles
from access.service.export_league import _by_scope
from access.service.membership import membership
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import Actor
from gamedays.models import Club, ClubHistoryEntry, League, SeasonLeagueTeam, Team
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


def sg_fixture():
    w = World()
    season = w.season
    league_a = w.a
    other_league = LeagueFactory(name="SG Other League")
    club_a = w.club_a
    club_b = w.club_b
    sg = TeamFactory(name="SG RBAC", description="SG RBAC", is_sg=True)
    sg.sg_clubs.add(club_a, club_b)
    row = SeasonLeagueTeam.objects.get(season=season, league=league_a)
    row.teams.add(sg)
    other_row = SeasonLeagueTeam.objects.create(season=season, league=other_league)
    other_row.teams.add(sg)
    return w, sg, club_a, club_b


class TestSGPredicates(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w, cls.sg, cls.club_a, cls.club_b = sg_fixture()
        cls.club_c = ClubFactory(name="SG RBAC Club C")
        cls.team_c = TeamFactory(
            name="SG RBAC Team C", description="SG RBAC Team C", club=cls.club_c
        )
        cls.own_team = cls.w.x

    def test_team_club_ids_include_sg_member_clubs(self):
        actor = Actor()
        with self.assertNumQueries(1):
            ids = predicates.team_club_ids(actor, self.sg.pk)
        assert ids == frozenset({self.club_a.pk, self.club_b.pk})
        with self.assertNumQueries(0):
            ids_again = predicates.team_club_ids(actor, self.sg.pk)
        assert ids_again == ids

    def test_team_club_ids_keep_single_club_teams(self):
        actor = Actor()
        with self.assertNumQueries(0):
            assert predicates.team_club_ids(actor, self.w.x.pk, self.w.x) == frozenset(
                {self.club_a.pk}
            )
        clubless = TeamFactory(
            name="SG RBAC Clubless",
            description="SG RBAC Clubless",
            is_sg=True,
        )
        with self.assertNumQueries(1):
            assert predicates.team_club_ids(actor, clubless.pk) == frozenset()
        with self.assertNumQueries(0):
            assert predicates.team_club_ids(actor, clubless.pk, clubless) == frozenset()
        bare_sg = TeamFactory(
            name="SG RBAC Bare", description="SG RBAC Bare", is_sg=True
        )
        with self.assertNumQueries(1):
            assert predicates.team_club_ids(actor, bare_sg.pk) == frozenset()

    def test_club_league_ids_include_leagues_of_sg_teams(self):
        actor = Actor()
        other_league = League.objects.get(name="SG Other League")
        with self.assertNumQueries(1):
            leagues = predicates.club_league_ids(actor, self.club_a.pk)
        assert {self.w.a.pk, other_league.pk} <= leagues


class TestSGRbac(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w, cls.sg, cls.club_a, cls.club_b = sg_fixture()
        cls.club_c = ClubFactory(name="SG RBAC Other Club")
        cls.manager_a = cls.w.user_with(
            "sg-manager-a", preset="CLUB_MANAGER", club=cls.club_a
        ).user
        cls.manager_b = cls.w.user_with(
            "sg-manager-b", preset="CLUB_MANAGER", club=cls.club_b
        ).user
        cls.other_manager = cls.w.user_with(
            "sg-manager-c", preset="CLUB_MANAGER", club=cls.club_c
        ).user
        cls.target = User.objects.create_user("sg-target")
        cls.target2 = User.objects.create_user("sg-target-2")

    # query-assertion-exempt: RBAC decision matrix outcome; the kernel query budget is pinned in policy/predicate tests
    def test_member_club_manager_manages_sg_roster_and_referees(self):
        for action in (
            "roster.read",
            "roster.edit",
            "transfer.approve",
            "people.manage",
            "officials.read_unmasked",
        ):
            assert can(Actor(user=self.manager_a), action, self.sg), action
            assert can(Actor(user=self.manager_b), action, self.sg), action
            assert not can(Actor(user=self.other_manager), action, self.sg), action
        # club.manage stays on the Club object, never the team.
        assert not can(Actor(user=self.manager_a), "club.manage", self.sg)
        assert can(Actor(user=self.manager_a), "club.manage", self.club_a)

    # query-assertion-exempt: RBAC decision outcome; the kernel query budget is pinned in policy/predicate tests
    def test_club_scope_does_not_reach_a_foreign_team(self):
        assert not can(Actor(user=self.manager_a), "roster.read", self.w.z)
        assert not can(
            Actor(user=self.other_manager), "officials.read_unmasked", self.sg
        )

    # query-assertion-exempt: delegation outcome; grant/revoke query budgets are pinned in test_club_scope
    def test_member_club_manager_appoints_team_manager_for_the_sg(self):
        # A member club manages roles on the SG team and its reach includes it.
        assert roles.reaches_team(Actor(user=self.manager_a), self.sg.pk)
        assert not roles.reaches_team(Actor(user=self.other_manager), self.sg.pk)
        presets, actions = roles.options(Actor(user=self.manager_a), self.sg)
        assert [option.key for option in presets] == [
            "TEAM_MANAGER",
            "SCOREKEEPER",
        ]
        assert any(option.key == "roster.edit" for option in actions)

        grant, created = Grant.objects.grant(
            self.target,
            preset="TEAM_MANAGER",
            team=self.sg,
            by=self.manager_a,
        )
        assert created
        assert grant.team_id == self.sg.pk
        assert can(Actor(user=self.target), "roster.read", self.sg)
        assert can(Actor(user=self.target), "roster.edit", self.sg)
        assert can(Actor(user=self.target), "officials.read_unmasked", self.sg)

        with self.assertRaises(DelegationError):
            Grant.objects.grant(
                self.target2,
                preset="TEAM_MANAGER",
                team=self.sg,
                by=self.other_manager,
            )

    # query-assertion-exempt: delegation refusal outcome; the refusal cost is checked in delegation tests
    def test_club_manager_cannot_grant_a_role_for_a_foreign_team(self):
        with self.assertRaises(DelegationError):
            Grant.objects.grant(
                self.target,
                preset="TEAM_MANAGER",
                team=self.w.z,
                by=self.manager_a,
            )

    # query-assertion-exempt: role page access and grant outcome; page cost is pinned in test_roles
    def test_member_club_manager_opens_and_grants_on_sg_team_roles_page(self):
        set_rollout(league="all", area="people", mode="on")
        url = reverse("access-roles-team", kwargs={"pk": self.sg.pk})
        self.client.force_login(self.manager_a)
        pin_request_path_caches()
        response = self.client.get(url)
        assert response.status_code == 200
        assert "TEAM_MANAGER" in {option.key for option in response.context["presets"]}
        pin_request_path_caches()
        response = self.client.post(
            url, {"user": self.target.username, "role": "TEAM_MANAGER"}
        )
        assert response.status_code == 303
        assert Grant.objects.filter(
            user=self.target, preset="TEAM_MANAGER", team=self.sg
        ).exists()

        self.client.force_login(self.other_manager)
        pin_request_path_caches()
        assert self.client.get(url).status_code == 403
        pin_request_path_caches()
        assert (
            self.client.post(
                url, {"user": self.target.username, "role": "SCOREKEEPER"}
            ).status_code
            == 403
        )

    # query-assertion-exempt: scope listing outcome; membership is one UNION query pinned in test_me_api
    def test_managed_scopes_and_membership_include_sg_teams_and_leagues(self):
        _leagues, teams, _clubs = roles.managed_scopes(Actor(user=self.manager_a))
        assert self.sg.pk in {team.pk for team in teams}
        member = membership(Actor(user=self.manager_a))
        assert self.w.a.pk in member.league_ids()
        assert self.manager_a.pk in {
            grant.user_id for grant in Grant.objects.filter(club=self.club_a)
        }

    # query-assertion-exempt: approver set outcome; request query budgets are pinned in test_access_requests
    def test_club_manager_can_be_approver_for_sg_team_requests(self):
        from access.service import requests

        target = requests.target("TEAM_MANAGER", team=self.sg)
        approvers = requests.approvers_for(target, requester_id=self.target.pk)
        assert self.manager_a in approvers
        assert self.manager_b in approvers
        assert self.other_manager not in approvers


class TestSGAdminForm(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.league = LeagueFactory(name="SG Admin League")
        cls.season = SeasonFactory(name="SG Admin Season")
        SeasonLeagueTeamFactory(season=cls.season, league=cls.league, teams=[])
        cls.club_a = ClubFactory(name="SG Admin Club A")
        cls.club_b = ClubFactory(name="SG Admin Club B")
        cls.club_c = ClubFactory(name="SG Admin Club C")

    def data(self, **overrides):
        data = {
            "name": "Admin SG",
            "description": "Admin SG",
            "location": "x",
            "league": self.league.pk,
            "is_sg": "on",
            "sg_clubs": [self.club_a.pk, self.club_b.pk],
        }
        data.update(overrides)
        return data

    def make_form(self, **overrides):
        form = TeamAdminForm(data=self.data(**overrides))
        form.fields["league"].queryset = League.objects.all().order_by("name")
        form.fields["sg_clubs"].queryset = Club.objects.all()
        return form

    # query-assertion-exempt: admin form validation outcome; model validation query cost is pinned in gamedays tests
    def test_form_accepts_an_sg_with_two_to_five_clubs(self):
        form = self.make_form()
        assert form.is_valid(), form.errors

    # query-assertion-exempt: admin form validation outcome; model validation query cost is pinned in gamedays tests
    def test_form_rejects_sg_member_count_outside_two_to_five(self):
        many = [
            club.pk
            for club in (
                self.club_a,
                self.club_b,
                self.club_c,
                ClubFactory(name="SG Admin Extra 1"),
                ClubFactory(name="SG Admin Extra 2"),
                ClubFactory(name="SG Admin Extra 3"),
            )
        ]
        for clubs in ([self.club_a.pk], many):
            form = self.make_form(sg_clubs=clubs)
            assert not form.is_valid()
            assert "sg_clubs" in form.errors

    # query-assertion-exempt: admin form validation outcome; no query budget
    def test_form_rejects_a_league_without_a_current_season(self):
        league = LeagueFactory(name="SG Admin No Season")
        form = self.make_form(league=league.pk)
        assert not form.is_valid()
        assert "__all__" in form.errors

    # query-assertion-exempt: admin form validation outcome; no extra query budget
    def test_form_rejects_sg_clubs_on_a_non_sg_and_single_club_teams(self):
        form = self.make_form(is_sg="", sg_clubs=[self.club_a.pk, self.club_b.pk])
        assert not form.is_valid()
        assert "sg_clubs" in form.errors

        team = TeamFactory(
            name="Existing Club Team",
            description="Existing Club Team",
            club=self.club_a,
        )
        form = TeamAdminForm(
            data=self.data(name=team.name, description=team.description),
            instance=team,
        )
        form.fields["league"].queryset = League.objects.all().order_by("name")
        form.fields["sg_clubs"].queryset = Club.objects.all()
        assert not form.is_valid()
        assert "is_sg" in form.errors


@override_settings(AUTHZ_CONTEXT=True)
class TestSGAdminClubChoices(TestCase):
    def setUp(self):
        self.w = World()
        self.manager = User.objects.create_user("sg-admin-club-choices")
        Grant.objects.grant(
            self.manager, preset="LEAGUE_ADMIN", league=self.w.a, by=SYSTEM
        )
        set_rollout(league=self.w.a, area="people", mode="on")
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        self.client.force_login(self.manager)

    # query-assertion-exempt: admin form choice outcome; page query budgets are pinned in league admin tests
    def test_team_admin_offers_only_clubs_with_teams_in_editable_leagues(self):
        response = self.client.get(reverse("access:gamedays_team_add"))
        assert response.status_code == 200
        form = response.context["adminform"].form
        assert set(form.fields["sg_clubs"].queryset.values_list("pk", flat=True)) == {
            self.w.club_a.pk
        }

    # query-assertion-exempt: admin form validation outcome; page query budgets are pinned in league admin tests
    def test_forged_foreign_club_is_refused_by_the_form(self):
        response = self.client.post(
            reverse("access:gamedays_team_add"),
            {
                "name": "Foreign Club SG",
                "description": "Foreign Club SG",
                "location": "x",
                "league": self.w.a.pk,
                "is_sg": "on",
                "sg_clubs": [self.w.club_b.pk],
            },
        )
        assert response.status_code == 200
        assert "sg_clubs" in response.context["adminform"].form.errors
        assert not Team.objects.filter(name="Foreign Club SG").exists()


class TestSGAdminSave(TestCase):
    def test_save_model_configures_memberships_and_audits_through_the_service(self):
        league = LeagueFactory(name="SG Save League")
        season = SeasonFactory(name="SG Save Season")
        SeasonLeagueTeamFactory(season=season, league=league, teams=[])
        club_a = ClubFactory(name="SG Save Club A")
        club_b = ClubFactory(name="SG Save Club B")
        user = User.objects.create_superuser("sg-save-admin")
        request = SimpleNamespace(user=user)
        admin = TeamAdmin(Team, league_admin_site)
        team = Team(
            name="SG Save Team",
            description="SG Save Team",
            location="x",
            is_sg=True,
        )
        form = SimpleNamespace(
            cleaned_data={
                "sg_clubs": [club_a, club_b],
                "league": league,
            }
        )
        with patch.object(admin, "guard"):
            with self.assertNumQueries(11):
                admin.save_model(request, team, form, False)
        assert team.pk is not None
        assert set(team.sg_clubs.values_list("pk", flat=True)) == {
            club_a.pk,
            club_b.pk,
        }
        assert set(
            ClubHistoryEntry.objects.filter(action="sg_member_added").values_list(
                "club_id", "actor_id"
            )
        ) == {(club_a.pk, user.pk), (club_b.pk, user.pk)}


class TestSGExportScope(TestCase):
    def test_league_export_scope_includes_sg_member_clubs(self):
        season = SeasonFactory(name="SG Export Season")
        league = LeagueFactory(name="SG Export League")
        club_a = ClubFactory(name="SG Export Club A")
        club_b = ClubFactory(name="SG Export Club B")
        sg = TeamFactory(name="SG Export", description="SG Export", is_sg=True)
        sg.sg_clubs.add(club_a, club_b)
        row = SeasonLeagueTeam.objects.create(season=season, league=league)
        row.teams.add(sg)

        with self.assertNumQueries(1):
            query = _by_scope(True)(league)
        sql = str(query)
        assert f"club:{club_a.pk}" in sql
        assert f"club:{club_b.pk}" in sql
        assert f"team:{sg.pk}" in sql
