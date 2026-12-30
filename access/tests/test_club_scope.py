"""Club scope, the CLUB_MANAGER preset, delegation and role pages (#3264)."""

import pytest
from django.contrib.auth.models import User
from django.utils import translation
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from access import actions as catalogue
from access import predicates
from access.menu import AccessMenu
from access.models import SYSTEM, AccessRequest, Grant, RoleAudit
from access.policy import DelegationError, Held, can, scopes_for
from access.service import invitations, requests as request_service, roles, seed
from access.service.export_league import _by_scope
from access.service.rollout import set_rollout
from access.templatetags.access_display import scope_name
from access.tests.world import World
from access.views.requests import _scope_names
from core.authz import Actor, Scopes
from gamedays.models import Club, League, SeasonLeagueTeam, Team


class ClubCatalogueTest(SimpleTestCase):
    def test_club_scope_helpers(self):
        assert catalogue.CLUB in catalogue.SCOPE_TYPES
        assert catalogue.scope_type_of(None, None, 3) == catalogue.CLUB
        assert catalogue.scope_key_of(None, None, 3) == "club:3"
        with translation.override("de"):
            assert str(catalogue.PRESETS["CLUB_MANAGER"].label) == "Vereinsmanager"
        with translation.override("en"):
            assert str(catalogue.PRESETS["CLUB_MANAGER"].label) == "Club manager"
        assert catalogue.PRESETS["CLUB_MANAGER"].scope == catalogue.CLUB
        assert "club.manage" in catalogue.PRESETS["CLUB_MANAGER"].actions
        assert "club.manage" in catalogue.PRESETS["LEAGUE_ADMIN"].actions
        assert catalogue.CLUB in catalogue.ACTIONS["club.manage"].scopes
        assert catalogue.CLUB in catalogue.ACTIONS["people.manage"].scopes
        assert catalogue.CLUB in catalogue.ACTIONS["officials.read_unmasked"].scopes
        assert "officials.read_unmasked" in catalogue.PRESETS["CLUB_MANAGER"].actions


class ClubGrantShapeTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("club-target")
        cls.boss = User.objects.create_user("club-boss")
        from gamedays.models import Club, League

        cls.club = Club.objects.create(name="Grant Shape Club")
        cls.league = League.objects.create(name="Grant Shape League")
        cls.team = cls.club.teams.model.objects.create(
            name="Grant Shape Team",
            description="Grant Shape Team",
            location="x",
        )

    def test_club_grant_derives_key_and_audits(self):
        Grant.objects.grant(self.boss, preset="SYSTEM_ADMIN", by=SYSTEM)
        RoleAudit.objects.all().delete()
        with self.assertNumQueries(7):
            grant, created = Grant.objects.grant(
                self.user,
                preset="CLUB_MANAGER",
                club=self.club,
                by=self.boss,
            )
        assert created
        assert grant.scope_key == f"club:{self.club.pk}"
        assert grant.grant_key == "preset:CLUB_MANAGER"
        audit = RoleAudit.objects.get()
        assert (audit.change, audit.preset_or_action, audit.scope_key) == (
            RoleAudit.GRANT,
            "CLUB_MANAGER",
            f"club:{self.club.pk}",
        )

    # query-assertion-exempt: refusal raises before any query
    def test_club_grant_invalid_shapes_refused(self):
        for kw in (
            dict(preset="CLUB_MANAGER"),
            dict(preset="CLUB_MANAGER", club=self.club, league=self.league),
            dict(preset="CLUB_MANAGER", club=self.club, team=self.team),
            dict(preset="LEAGUE_ADMIN", club=self.club),
            dict(action="club.manage", team=self.team),
        ):
            with self.subTest(kw=kw), pytest.raises(Exception):
                Grant.objects.grant(self.user, by=SYSTEM, **kw)
        assert Grant.objects.count() == 0

    def test_club_manager_grant_revokes_and_audits(self):
        Grant.objects.grant(self.boss, preset="SYSTEM_ADMIN", by=SYSTEM)
        with self.assertNumQueries(6):
            grant, _ = Grant.objects.grant(
                self.user, preset="CLUB_MANAGER", club=self.club, by=SYSTEM
            )
        assert Grant.objects.filter(pk=grant.pk, club=self.club).exists()
        with self.assertNumQueries(3):
            Grant.objects.revoke(grant, by=SYSTEM)
        assert not Grant.objects.filter(pk=grant.pk).exists()
        assert RoleAudit.objects.filter(change=RoleAudit.REVOKE).count() == 1


class ClubPolicyTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.manager = cls.w.user_with(
            "club-manager", preset="CLUB_MANAGER", club=cls.w.club_a
        )
        cls.other = cls.w.user_with(
            "other-club-manager", preset="CLUB_MANAGER", club=cls.w.club_b
        )
        cls.la_a = cls.w.user_with("la-a", preset="LEAGUE_ADMIN", league=cls.w.a)
        cls.la_b = cls.w.user_with("la-b", preset="LEAGUE_ADMIN", league=cls.w.b)

    def test_club_manager_reaches_own_club_only(self):
        w = self.w
        with self.assertNumQueries(1):
            assert can(w.fresh(self.manager), "club.manage", w.club_a)
        assert not can(w.fresh(self.manager), "club.manage", w.club_b)
        assert not can(w.fresh(self.manager), "club.manage", w.x)
        assert not can(w.fresh(self.manager), "game.score", w.g1)
        assert can(w.fresh(self.manager), "club.manage", w.club_a, league=w.a)
        assert not can(w.fresh(self.manager), "club.manage", w.club_a, league=w.b)
        assert not can(w.fresh(self.other), "club.manage", w.club_a)
        assert can(w.fresh(self.other), "club.manage", w.club_b)

    def test_club_manager_reads_unmasked_names_of_own_club_only(self):
        w = self.w
        with self.assertNumQueries(1):
            assert can(w.fresh(self.manager), "officials.read_unmasked", w.x)
        assert can(w.fresh(self.manager), "officials.read_unmasked", w.y)
        assert not can(w.fresh(self.manager), "officials.read_unmasked", w.z)
        assert not can(w.fresh(self.other), "officials.read_unmasked", w.x)
        assert can(w.fresh(self.other), "officials.read_unmasked", w.z)
        assert not can(w.fresh(self.manager), "officials.read_unmasked", w.g1)
        # only read_unmasked reaches the club's teams; club.manage stays on Club
        assert not can(w.fresh(self.manager), "club.manage", w.x)

    def test_scopes_for_includes_club(self):
        with self.assertNumQueries(1):
            got = scopes_for(self.manager, "club.manage")
        assert got == Scopes(
            False, frozenset(), frozenset(), frozenset({self.w.club_a.pk})
        )

    def test_league_admin_reaches_clubs_of_its_league_only(self):
        w = self.w
        with self.assertNumQueries(2):
            assert can(w.fresh(self.la_a), "club.manage", w.club_a)
        assert can(w.fresh(self.la_a), "club.manage", w.club_a, league=w.a)
        assert not can(w.fresh(self.la_a), "club.manage", w.club_a, league=w.b)
        assert not can(w.fresh(self.la_a), "club.manage", w.club_b)
        assert not can(w.fresh(self.la_b), "club.manage", w.club_a)
        assert can(w.fresh(self.la_b), "club.manage", w.club_b)

    def test_club_of(self):
        w = self.w
        assert predicates.club_of(w.club_a) == w.club_a.pk
        assert predicates.club_of(w.x) is None
        assert predicates.club_of(object()) is None
        with self.assertNumQueries(1):
            assert predicates.league_ids_of(Actor(), w.club_a) == frozenset({w.a.pk})


class ClubDelegationTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.sa = User.objects.create_user("sa")
        Grant.objects.grant(cls.sa, preset="SYSTEM_ADMIN", by=SYSTEM)
        cls.la_a = User.objects.create_user("la-a")
        Grant.objects.grant(cls.la_a, preset="LEAGUE_ADMIN", league=cls.w.a, by=SYSTEM)
        cls.la_b = User.objects.create_user("la-b")
        Grant.objects.grant(cls.la_b, preset="LEAGUE_ADMIN", league=cls.w.b, by=SYSTEM)
        cls.target = User.objects.create_user("target")
        cls.target2 = User.objects.create_user("target2")

    # query-assertion-exempt: R66 rule outcomes
    def test_league_admin_appoints_club_manager_for_own_league_club(self):
        grant, created = Grant.objects.grant(
            self.target,
            preset="CLUB_MANAGER",
            club=self.w.club_a,
            by=self.la_a,
        )
        assert created and grant.club_id == self.w.club_a.pk
        audit = RoleAudit.objects.get(subject=self.target)
        assert audit.actor_id == self.la_a.pk
        with pytest.raises(DelegationError):
            Grant.objects.grant(
                self.target2,
                preset="CLUB_MANAGER",
                club=self.w.club_a,
                by=self.la_b,
            )
        with pytest.raises(DelegationError):
            Grant.objects.grant(
                self.target2,
                preset="CLUB_MANAGER",
                club=self.w.club_b,
                by=self.la_a,
            )
        with pytest.raises(DelegationError):
            Grant.objects.grant(
                self.target2,
                preset="CLUB_MANAGER",
                club=self.w.club_a,
                by=self.target2,
            )

    # query-assertion-exempt: R66 rule outcomes
    def test_club_manager_gives_co_manager_only_for_own_club(self):
        manager = User.objects.create_user("manager")
        Grant.objects.grant(
            manager, preset="CLUB_MANAGER", club=self.w.club_a, by=SYSTEM
        )
        grant, created = Grant.objects.grant(
            self.target,
            preset="CLUB_MANAGER",
            club=self.w.club_a,
            by=manager,
        )
        assert created
        with pytest.raises(DelegationError):
            Grant.objects.grant(
                self.target2,
                preset="CLUB_MANAGER",
                club=self.w.club_b,
                by=manager,
            )
        Grant.objects.revoke(grant, by=manager)
        assert not Grant.objects.filter(pk=grant.pk).exists()

    # query-assertion-exempt: R66 rule outcomes
    def test_the_last_club_manager_cannot_be_removed(self):
        sole, _ = Grant.objects.grant(
            self.target,
            preset="CLUB_MANAGER",
            club=self.w.club_a,
            by=self.la_a,
        )
        with pytest.raises(DelegationError):
            Grant.objects.revoke(sole, by=self.la_a)
        assert Grant.objects.filter(pk=sole.pk).exists()
        second, _ = Grant.objects.grant(
            self.target2,
            preset="CLUB_MANAGER",
            club=self.w.club_a,
            by=self.la_a,
        )
        Grant.objects.revoke(sole, by=self.la_a)
        assert not Grant.objects.filter(pk=sole.pk).exists()
        assert Grant.objects.filter(pk=second.pk).exists()

    # query-assertion-exempt: R66 rule outcomes
    def test_self_grant_and_other_league_revoke_refused(self):
        with pytest.raises(DelegationError):
            Grant.objects.grant(
                self.la_a,
                preset="CLUB_MANAGER",
                club=self.w.club_a,
                by=self.la_a,
            )
        row, _ = Grant.objects.grant(
            self.target,
            preset="CLUB_MANAGER",
            club=self.w.club_a,
            by=self.la_a,
        )
        Grant.objects.grant(
            self.target2,
            preset="CLUB_MANAGER",
            club=self.w.club_a,
            by=SYSTEM,
        )
        with pytest.raises(DelegationError):
            Grant.objects.revoke(row, by=self.la_b)
        Grant.objects.revoke(row, by=self.la_a)
        assert not Grant.objects.filter(pk=row.pk).exists()


class ClubRolesPageTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.la = User.objects.create_user("la-page")
        Grant.objects.grant(cls.la, preset="LEAGUE_ADMIN", league=cls.w.a, by=SYSTEM)
        cls.other_la = User.objects.create_user("la-page-other")
        Grant.objects.grant(
            cls.other_la, preset="LEAGUE_ADMIN", league=cls.w.b, by=SYSTEM
        )
        cls.manager = User.objects.create_user("club-page-manager")
        Grant.objects.grant(
            cls.manager, preset="CLUB_MANAGER", club=cls.w.club_a, by=SYSTEM
        )
        cls.other_manager = User.objects.create_user("club-page-other")
        Grant.objects.grant(
            cls.other_manager, preset="CLUB_MANAGER", club=cls.w.club_b, by=SYSTEM
        )
        cls.target = User.objects.create_user("club-page-target")

    def setUp(self):
        set_rollout(league=self.w.a, area="people", mode="on")
        set_rollout(league=self.w.b, area="people", mode="on")

    def url(self, club=None):
        from django.urls import reverse

        return reverse("access-roles-club", kwargs={"pk": (club or self.w.club_a).pk})

    # query-assertion-exempt: page access outcomes
    def test_club_roles_page_scoped_and_grant_works(self):
        self.client.force_login(self.la)
        response = self.client.get(self.url())
        assert response.status_code == 200
        assert "Vereinsmanager" in response.content.decode()
        assert [o.key for o in response.context["presets"] if o.key == "CLUB_MANAGER"]
        self.client.force_login(self.other_la)
        assert self.client.get(self.url()).status_code == 403
        self.client.force_login(self.manager)
        assert self.client.get(self.url()).status_code == 200
        assert self.client.get(self.url(self.w.club_b)).status_code == 403
        self.client.force_login(self.other_manager)
        assert self.client.get(self.url()).status_code == 403

        self.client.force_login(self.la)
        response = self.client.post(
            self.url(), {"user": "club-page-target", "role": "CLUB_MANAGER"}
        )
        assert response.status_code == 303
        assert Grant.objects.filter(
            user=self.target, preset="CLUB_MANAGER", club=self.w.club_a
        ).exists()

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: menu entry outcome
    def test_people_index_and_menu_for_club_manager(self):
        # the club manager sees the club in the people index and the menu
        self.client.force_login(self.manager)
        response = self.client.get(reverse("access-people"))
        assert response.status_code == 200
        assert self.w.club_a.name in response.content.decode()

        class Req:
            user = self.manager

        items = AccessMenu().get_menu_items(Req())
        assert items and items[0]["url"] == reverse("access-people")

        # a club whose league has people off is not offered
        set_rollout(league=self.w.a, area="people", mode="off")
        assert AccessMenu().get_menu_items(Req()) == []

    # query-assertion-exempt: options outcome
    def test_roles_options_and_reaches_club_deny_outsiders(self):
        other = Actor(user=self.other_manager)
        assert roles.reaches_club(other, self.w.club_a.pk) is False
        assert roles.options(other, self.w.club_a) == ([], [])
        assert not any(row.revocable for row in roles.grants_in(other, self.w.club_a))

    # query-assertion-exempt: last-holder protection outcome
    def test_last_club_manager_cannot_be_revoked_and_second_frees_it(self):
        self.client.force_login(self.la)
        response = self.client.get(self.url())
        row = next(
            r for r in response.context["grants"] if r.username == "club-page-manager"
        )
        assert not row.revocable and row.revoke_reason
        sole = Grant.objects.get(user=self.manager)
        with pytest.raises(roles.RoleError):
            roles.revoke(Actor(user=self.la), self.w.club_a, sole.pk)
        assert Grant.objects.filter(pk=sole.pk).exists()

        Grant.objects.grant(
            self.target,
            preset="CLUB_MANAGER",
            club=self.w.club_a,
            by=SYSTEM,
        )
        response = self.client.get(self.url())
        row = next(
            r for r in response.context["grants"] if r.username == "club-page-manager"
        )
        assert row.revocable
        roles.revoke(Actor(user=self.la), self.w.club_a, sole.pk)
        assert not Grant.objects.filter(pk=sole.pk).exists()

    # query-assertion-exempt: helper content only
    def test_club_roles_page_club_holders_branch(self):
        club = Club.objects.create(name="Empty Roles Club")
        assert roles.grants_in(Actor(user=self.la), club) == []
        assert roles._active_club_holders(club.pk) == set()

    # query-assertion-exempt: branch content only
    def test_league_roles_page_tolerates_a_team_without_club(self):
        team = Team.objects.create(name="NoClub", description="NoClub", location="x")
        SeasonLeagueTeam.objects.get(season=self.w.season, league=self.w.a).teams.add(
            team
        )
        self.client.force_login(self.la)
        response = self.client.get(
            reverse("access-roles-league", kwargs={"pk": self.w.a.pk})
        )
        assert response.status_code == 200


class ClubMembershipTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.manager = User.objects.create_user("club-member")
        Grant.objects.grant(
            cls.manager,
            preset="CLUB_MANAGER",
            club=cls.w.club_a,
            by=SYSTEM,
        )

    def test_me_leagues_and_permissions_include_club_membership(self):
        from gamedays.tests.setup_factories.request_caches import (
            pin_request_path_caches,
        )

        self.client.force_login(self.manager)
        pin_request_path_caches()
        with self.assertNumQueries(4):
            leagues = self.client.get("/api/me/leagues/").json()
        assert leagues == [
            {
                "slug": "a",
                "name": "A",
                "roles": ["CLUB_MANAGER"],
                "teams": [],
            }
        ]
        with self.assertNumQueries(4):
            permissions = self.client.get("/api/me/permissions/?league=a").json()
        assert permissions["actions"] == sorted(
            catalogue.PRESETS["CLUB_MANAGER"].actions
        )
        with self.assertNumQueries(4):
            elsewhere = self.client.get("/api/me/permissions/?league=b").json()
        assert elsewhere["actions"] == []

    # query-assertion-exempt: helper content only
    def test_scope_names_and_display_handle_club_grants(self):
        held = Held(
            frozenset({"club.manage"}),
            None,
            None,
            "CLUB_MANAGER",
            self.w.club_a.pk,
        )
        assert scope_name(held, {f"club:{self.w.club_a.pk}": "Club A"}) == "Club A"
        names = _scope_names([held])
        assert names[f"club:{self.w.club_a.pk}"] == self.w.club_a.name


class ClubInvitationTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.la = User.objects.create_user("club-inv-la")
        Grant.objects.grant(cls.la, preset="LEAGUE_ADMIN", league=cls.w.a, by=SYSTEM)
        cls.other_la = User.objects.create_user("club-inv-other-la")
        Grant.objects.grant(
            cls.other_la, preset="LEAGUE_ADMIN", league=cls.w.b, by=SYSTEM
        )
        cls.invitee = User.objects.create_user("club-invitee", email="invitee@x.test")

    # query-assertion-exempt: invitation lifecycle outcome
    def test_club_invitation_create_regenerate_accept_and_audit(self):
        row, token = invitations.create(
            Actor(user=self.la), self.w.club_a, "invitee@x.test", "CLUB_MANAGER"
        )
        assert row.club_id == self.w.club_a.pk
        assert row.scope_key == f"club:{self.w.club_a.pk}"
        assert invitations.pending_in(self.w.club_a) == [row]
        assert row.scope == self.w.club_a
        row, token = invitations.regenerate(Actor(user=self.la), self.w.club_a, row.pk)
        grant = invitations.accept(row, self.invitee)
        assert (grant.preset, grant.club_id) == ("CLUB_MANAGER", self.w.club_a.pk)
        audit = RoleAudit.objects.get(subject=self.invitee)
        assert audit.actor_id == self.la.pk and audit.scope_key == row.scope_key
        with pytest.raises(roles.RoleError):
            invitations.create(
                Actor(user=self.other_la),
                self.w.club_a,
                "invitee2@x.test",
                "CLUB_MANAGER",
            )
        other, _ = invitations.create(
            Actor(user=self.la),
            self.w.club_a,
            "invitee3@x.test",
            "CLUB_MANAGER",
        )
        withdrawn = invitations.withdraw(Actor(user=self.la), self.w.club_a, other.pk)
        assert withdrawn.withdrawn_at is not None

    # query-assertion-exempt: invitation refusal outcome
    def test_accept_refuses_when_the_inviter_no_longer_reaches_the_club(self):
        row, _token = invitations.create(
            Actor(user=self.la),
            self.w.club_a,
            "invitee@x.test",
            "CLUB_MANAGER",
        )
        for grant in Grant.objects.filter(user=self.la):
            Grant.objects.revoke(grant, by=SYSTEM)
        with pytest.raises(invitations.InvitationError):
            invitations.accept(row, self.invitee)


class ClubAccessRequestTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.la = User.objects.create_user("club-req-la")
        Grant.objects.grant(cls.la, preset="LEAGUE_ADMIN", league=cls.w.a, by=SYSTEM)
        cls.sa = User.objects.create_user("club-req-sa")
        Grant.objects.grant(cls.sa, preset="SYSTEM_ADMIN", by=SYSTEM)
        cls.requester = User.objects.create_user("club-requester")

    def setUp(self):
        set_rollout(league=self.w.a, area="people", mode="on")

    # query-assertion-exempt: request lifecycle outcome
    def test_club_manager_request_is_filed_approved_and_audited(self):
        league, team, club = request_service.parse_scope_parts(
            f"club:{self.w.club_a.pk}"
        )
        assert (league, team, club) == (None, None, self.w.club_a)
        with pytest.raises(LookupError):
            request_service.parse_scope(f"club:{self.w.club_a.pk}")
        target = request_service.target("CLUB_MANAGER", club=club)
        assert target.scope == self.w.club_a
        row = request_service.file(Actor(user=self.requester), target, "bitte")
        assert (row.club_id, row.scope_key) == (
            self.w.club_a.pk,
            f"club:{self.w.club_a.pk}",
        )
        assert row in request_service.inbox(Actor(user=self.la))
        # the system admin's inbox computes the lower approvers for club rows
        assert request_service.inbox(Actor(user=self.sa)) == []
        assert self.la.pk in {
            u.pk for u in request_service.approvers_for(target, self.requester.pk)
        }
        decided = request_service.decide(Actor(user=self.la), row.pk, True, "ok")
        assert decided.state == AccessRequest.APPROVED
        grant = Grant.objects.get(user=self.requester)
        assert (grant.preset, grant.club_id) == ("CLUB_MANAGER", self.w.club_a.pk)

    # query-assertion-exempt: seed validation only
    def test_seed_csv_refuses_a_club_preset_row(self):
        problems, row = seed._check(
            2,
            {
                "username": self.requester.username,
                "preset": "CLUB_MANAGER",
                "team": "",
                "source": "named",
                "verdict": "grant",
            },
            {self.requester.username: self.requester},
            {},
            self.w.a,
        )
        assert row is None and any("needs a club" in problem for problem in problems)

    # query-assertion-exempt: migration data step only
    def test_export_scope_filter_includes_club_rows(self):
        with self.assertNumQueries(1):
            query = _by_scope(True)(self.w.a)
        assert f"club:{self.w.club_a.pk}" in str(query)

    # query-assertion-exempt: migration data step only
    def test_reverse_data_step_deletes_only_club_scoped_rows(self):
        import importlib
        from datetime import timedelta
        from types import SimpleNamespace

        from django.apps import apps
        from django.utils import timezone

        from access.models import AccessRequest, Invitation

        migration = importlib.import_module("access.migrations.0010_club_scope")
        club_grant, _ = Grant.objects.grant(
            self.requester,
            preset="CLUB_MANAGER",
            club=self.w.club_a,
            by=SYSTEM,
        )
        team_grant, _ = Grant.objects.grant(
            self.requester,
            preset="SCOREKEEPER",
            team=self.w.x,
            by=SYSTEM,
        )
        expires = timezone.now() + timedelta(days=1)
        club_invite = Invitation(
            email="club@x.test",
            preset="CLUB_MANAGER",
            club=self.w.club_a,
            created_by=self.la,
            expires_at=expires,
        )
        club_invite.new_token()
        club_invite.save()
        team_invite = Invitation(
            email="team@x.test",
            preset="SCOREKEEPER",
            team=self.w.x,
            created_by=self.la,
            expires_at=expires,
        )
        team_invite.new_token()
        team_invite.save()
        club_request = AccessRequest.objects.create(
            requester=self.requester,
            preset="CLUB_MANAGER",
            club=self.w.club_a,
            expires_at=expires,
        )
        team_request = AccessRequest.objects.create(
            requester=self.requester,
            preset="SCOREKEEPER",
            team=self.w.x,
            expires_at=expires,
        )
        schema_editor = SimpleNamespace(connection=SimpleNamespace(alias="default"))
        migration.remove_club_scope(apps, schema_editor)
        assert not Grant.objects.filter(pk=club_grant.pk).exists()
        assert Grant.objects.filter(pk=team_grant.pk).exists()
        assert not Invitation.objects.filter(pk=club_invite.pk).exists()
        assert Invitation.objects.filter(pk=team_invite.pk).exists()
        assert not AccessRequest.objects.filter(pk=club_request.pk).exists()
        assert AccessRequest.objects.filter(pk=team_request.pk).exists()
