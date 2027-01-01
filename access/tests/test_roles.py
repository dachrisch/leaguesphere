"""R4-1: league and team role management pages (R40, R66, D17, D42)."""

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import resolve, reverse

from access.menu import AccessMenu
from access.models import SYSTEM, Grant, RoleAudit
from access.service import roles
from access.service.rollout import set_rollout
from access.tests.world import World
from access.views.switch import SwitchLeagueView
from core.authz import Actor
from gamedays.models import Team
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


class RolesTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        w = cls.w
        cls.la = User.objects.create_user("la")
        Grant.objects.grant(cls.la, preset="LEAGUE_ADMIN", league=w.a, by=SYSTEM)
        cls.tm = User.objects.create_user("tm")
        Grant.objects.grant(cls.tm, preset="TEAM_MANAGER", team=w.x, by=SYSTEM)
        cls.account = User.objects.create_user("X-account")
        Grant.objects.grant(
            cls.account,
            preset="TEAM_ACCOUNT",
            team=w.x,
            by=SYSTEM,
            source="team_account",
        )
        cls.target = User.objects.create_user("target", email="t@example.org")

    def on(self, league=None):
        set_rollout(league=league or self.w.a, area="people", mode="on")

    def league_url(self, league=None):
        return reverse("access-roles-league", kwargs={"pk": (league or self.w.a).pk})

    def team_url(self, team=None):
        return reverse("access-roles-team", kwargs={"pk": (team or self.w.x).pk})

    def get(self, user, url, queries=None):
        self.client.force_login(user)
        pin_request_path_caches()
        if queries is None:
            return self.client.get(url)
        with self.assertNumQueries(queries):
            return self.client.get(url)

    def post(self, user, url, data):
        self.client.force_login(user)
        return self.client.post(url, data)


class OffTest(RolesTestBase):
    """Area *off* (and *shadow*): nobody manages roles in the app (today)."""

    def test_league_admin_refused_while_off(self):
        # league, rollout rows, session, user, the 403 page's league menu
        assert self.get(self.la, self.league_url(), queries=5).status_code == 403
        assert self.get(self.tm, self.team_url(), queries=5).status_code == 403
        # session, user, grants, leagues, rollout rows, the 403 page's league menu
        assert self.get(self.la, reverse("access-people"), queries=6).status_code == 403

    # query-assertion-exempt: a refused POST; the refusal cost is measured in test_league_admin_refused_while_off
    def test_shadow_still_refuses_and_grants_nothing(self):
        set_rollout(league=self.w.a, area="people", mode="shadow")
        response = self.post(
            self.la, self.league_url(), {"user": "target", "role": "LEAGUE_ADMIN"}
        )
        assert response.status_code == 403
        assert not Grant.objects.filter(user=self.target).exists()

    def test_anonymous_goes_to_login(self):
        pin_request_path_caches()
        with self.assertNumQueries(2):  # the league, the rollout rows
            response = self.client.get(self.league_url())
        assert response.status_code == 302 and "login" in response["Location"]
        pin_request_path_caches()
        with self.assertNumQueries(0):
            response = self.client.get(reverse("access-people"))
        assert response.status_code == 302

    def test_missing_scope_is_404(self):
        self.on()
        url = reverse("access-roles-team", kwargs={"pk": 99999})
        assert self.get(self.la, url, queries=4).status_code == 404


class LeaguePageTest(RolesTestBase):
    def setUp(self):
        self.on()

    def test_league_admin_sees_roles_and_current_teams(self):
        # league, rollout, session, user, grants, list grants, sources,
        # holders, the season's teams, their current leagues, the teams,
        # the teams' role holders (UI review #3146, LOW 17), pending
        # invitations (R4-2), the league menu
        response = self.get(self.la, self.league_url(), queries=14)
        assert response.status_code == 200
        body = response.content.decode()
        assert "la" in body and "Liga-Admin" in body
        assert [t.name for t in response.context["teams"]] == ["X", "Y"]
        keys = [o.key for o in response.context["presets"]]
        assert keys == ["LEAGUE_ADMIN"]  # presets first; team presets live on teams
        actions = [o.key for o in response.context["single_actions"]]
        assert "game.score" in actions and "league.create" not in actions
        # the last people.manage holder is protected: no remove button for
        # oneself, and the row says why (UI review #3146, LOW 16)
        assert not any(r.revocable for r in response.context["grants"])
        assert all(r.revoke_reason for r in response.context["grants"])
        assert "Eigene Rolle" in body

    # query-assertion-exempt: template link only; the page cost is measured in test_league_admin_sees_roles_and_current_teams
    def test_league_admin_gets_the_audit_link_for_their_league(self):
        response = self.get(self.la, self.league_url())
        assert response.status_code == 200
        audit_url = reverse("access-audit-league", kwargs={"pk": self.w.a.pk})
        body = response.content.decode()
        assert f'class="btn btn-sm btn-outline-secondary" href="{audit_url}"' in body
        assert body.count(f'href="{audit_url}"') == 1

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: template link only; the page cost is measured in test_league_admin_sees_roles_and_current_teams
    def test_audit_button_switches_the_league_context_in_the_background(self):
        self.client.force_login(self.la)
        session = self.client.session
        session["active_league"] = self.w.b.pk
        session.save()
        pin_request_path_caches()
        response = self.client.get(self.league_url())
        assert response.status_code == 200
        audit_url = reverse("access-audit-league", kwargs={"pk": self.w.a.pk})
        body = response.content.decode()
        assert 'action="/access/switch-league/"' in body
        assert f'name="league" type="hidden" value="{self.w.a.slug}"' in body
        assert f'name="next" type="hidden" value="{audit_url}"' in body
        assert f'href="{audit_url}"' not in body

    # query-assertion-exempt: template link only; the page cost is measured in test_league_admin_sees_roles_and_current_teams
    def test_system_admin_gets_a_prominent_audit_link_on_the_league_page(self):
        sa = User.objects.create_user("sa-audit-link")
        Grant.objects.grant(sa, preset="SYSTEM_ADMIN", by=SYSTEM)
        response = self.get(sa, self.league_url())
        assert response.status_code == 200
        audit_url = reverse("access-audit-league", kwargs={"pk": self.w.a.pk})
        body = response.content.decode()
        assert f'class="btn btn-sm btn-outline-secondary" href="{audit_url}"' in body
        assert body.count(f'href="{audit_url}"') == 1

    # query-assertion-exempt: template label only; the page cost is measured in test_league_admin_sees_roles_and_current_teams
    def test_league_page_shows_the_full_team_name(self):
        # F11: the league page names a team by its description (full name)
        Team.objects.filter(pk=self.w.x.pk).update(description="Munich Spatzen 2")
        response = self.get(self.la, self.league_url())
        body = response.content.decode()
        assert "Munich Spatzen 2" in body
        assert f">{self.w.x.name}<" not in body

    # query-assertion-exempt: counts and labels only; the page cost is measured in test_league_admin_sees_roles_and_current_teams
    def test_league_page_counts_role_holders_per_team(self):
        # a second role for tm on X is still one person; an inactive account
        # and a league grant are not a team's holders
        Grant.objects.grant(self.tm, preset="SCOREKEEPER", team=self.w.x, by=SYSTEM)
        gone = User.objects.create_user("gone", is_active=False)
        Grant.objects.grant(gone, preset="SCOREKEEPER", team=self.w.x, by=SYSTEM)
        Grant.objects.grant(self.target, preset="SCOREKEEPER", team=self.w.y, by=SYSTEM)
        response = self.get(self.la, self.league_url())
        holders = {t.name: t.holders for t in response.context["teams"]}
        assert holders == {"X": 2, "Y": 1}  # tm + the team account; target
        body = response.content.decode()
        assert "2 Personen" in body and "1 Person" in body

    # query-assertion-exempt: template markup only; the page cost is measured in test_league_admin_sees_roles_and_current_teams
    def test_one_role_picker_and_a_confirmation_before_revoking(self):
        co = Grant.objects.grant(
            self.target, preset="LEAGUE_ADMIN", league=self.w.a, by=self.la
        )[0]
        response = self.get(self.la, self.league_url())
        body = response.content.decode()
        # HIGH 3: the revoke asks first and names what is lost
        assert "wirklich entfernen" in body
        assert "nicht rückgängig" in body
        # MEDIUM 13: the grant form picks the role like the invite form does
        assert '<select class="form-select" id="grant-role" name="role"' in body
        assert 'type="radio"' not in body
        # MEDIUM 12: no muted uppercase h6 headings left
        assert "text-uppercase" not in body
        # MEDIUM 9: the origin values are explained
        assert "Demo-Daten" in body and "gemeinsames Teamkonto" in body
        rows = {r.username: r for r in response.context["grants"]}
        assert rows["la"].revoke_reason and not rows["la"].revocable
        assert rows["target"].revocable and rows["target"].revoke_reason == ""
        assert co.pk == rows["target"].pk

    # query-assertion-exempt: the row's reason only; the page cost is measured in test_league_admin_sees_roles_and_current_teams
    def test_reason_for_a_row_the_actor_cannot_revoke(self):
        watcher = User.objects.create_user("watcher")
        Grant.objects.grant(watcher, action="people.manage", league=self.w.a, by=SYSTEM)
        response = self.get(watcher, self.league_url())
        rows = {r.username: r for r in response.context["grants"]}
        assert not rows["la"].revocable
        assert rows["la"].revoke_reason == "Deine Rechte reichen für diese Rolle nicht."
        assert "Deine Rechte reichen" in response.content.decode()

    def test_other_league_refused(self):
        self.on(self.w.b)
        assert self.get(self.la, self.league_url(self.w.b), queries=6).status_code == (
            403
        )

    def test_grant_co_admin_is_audited_and_effective_next_request(self):
        self.client.force_login(self.la)
        pin_request_path_caches()
        # session, user, rollout, league, grants, the account, the page's
        # shared-account check, the existing grant, the kernel's own grantor
        # check, the model's D42 check, savepoint, insert, audit, release
        with self.assertNumQueries(14):
            response = self.client.post(
                self.league_url(), {"user": "T@example.org", "role": "LEAGUE_ADMIN"}
            )
        assert response.status_code == 303
        grant = Grant.objects.get(user=self.target)
        assert (grant.preset, grant.league_id) == ("LEAGUE_ADMIN", self.w.a.pk)
        audit = RoleAudit.objects.get(subject=self.target)
        assert (audit.actor_id, audit.change) == (self.la.pk, RoleAudit.GRANT)
        # the next request of the grantee opens the page
        assert self.get(self.target, self.league_url()).status_code == 200

    def test_revoke_co_admin_then_last_holder_protected(self):
        co = Grant.objects.grant(
            self.target, preset="LEAGUE_ADMIN", league=self.w.a, by=self.la
        )[0]
        response = self.get(self.la, self.league_url())
        assert [r.pk for r in response.context["grants"] if r.revocable] == [co.pk]
        pin_request_path_caches()
        # session, user, rollout, league, grants; the transaction: savepoint,
        # the holders' lock, the grant, holders, the kernel's stored row,
        # grantor grants and last-holder check, delete, audit, release
        with self.assertNumQueries(16):
            self.client.post(self.league_url(), {"revoke": co.pk})
        assert not Grant.objects.filter(pk=co.pk).exists()
        audit = RoleAudit.objects.filter(change=RoleAudit.REVOKE).get()
        assert audit.actor_id == self.la.pk
        # the remaining admin cannot be removed, not even by a system admin
        sa = User.objects.create_user("sa")
        Grant.objects.grant(sa, preset="SYSTEM_ADMIN", by=SYSTEM)
        own = Grant.objects.get(user=self.la)
        page = self.get(sa, self.league_url())
        row = next(r for r in page.context["grants"] if r.username == "la")
        assert row.revoke_reason == "Letzte Person mit Rollenverwaltung in dieser Liga."
        response = self.post(sa, self.league_url(), {"revoke": own.pk})
        assert response.status_code == 303
        assert Grant.objects.filter(pk=own.pk).exists()

    # query-assertion-exempt: rule outcomes; a grant POST is measured in test_grant_co_admin_is_audited_and_effective_next_request
    def test_self_grant_and_unknown_inputs_refused(self):
        for data in (
            {"user": "la", "role": "game.score"},
            {"user": "nobody", "role": "LEAGUE_ADMIN"},
            {"user": "", "role": "LEAGUE_ADMIN"},
            {"user": "target", "role": "SYSTEM_ADMIN"},
            {"user": "target", "role": "nope"},
            {"user": "target", "role": "league.create"},
            {"user": "target", "role": "TEAM_MANAGER"},  # a team preset: wrong scope
        ):
            self.post(self.la, self.league_url(), data)
        assert not Grant.objects.filter(user__in=[self.target]).exists()
        assert Grant.objects.filter(user=self.la).count() == 1

    # query-assertion-exempt: rule outcome; a grant POST is measured in test_grant_co_admin_is_audited_and_effective_next_request
    def test_duplicate_grant_reported(self):
        data = {"user": "target", "role": "game.score"}
        self.post(self.la, self.league_url(), data)
        response = self.client.post(self.league_url(), data, follow=True)
        assert "schon" in response.content.decode()
        assert Grant.objects.filter(user=self.target).count() == 1

    # query-assertion-exempt: rule outcome; a revoke POST is measured in test_revoke_co_admin_then_last_holder_protected
    def test_revoke_of_another_scope_or_bad_pk_refused(self):
        tm_grant = Grant.objects.get(user=self.tm)
        for value in (tm_grant.pk, "x"):
            self.post(self.la, self.league_url(), {"revoke": value})
        assert Grant.objects.filter(pk=tm_grant.pk).exists()

    # query-assertion-exempt: content of an empty league; the page cost is measured in test_league_admin_sees_roles_and_current_teams
    def test_league_without_season_lists_no_teams(self):
        from gamedays.models import League

        empty = League.objects.create(name="Empty")
        from access.service.rollout import seed_rows

        seed_rows(empty)
        set_rollout(league=empty, area="people", mode="on")
        sa = User.objects.create_user("sa")
        Grant.objects.grant(sa, preset="SYSTEM_ADMIN", by=SYSTEM)
        response = self.get(sa, self.league_url(empty))
        assert response.status_code == 200 and response.context["teams"] == []


class TeamPageTest(RolesTestBase):
    def setUp(self):
        self.on()

    def test_team_page_shows_team_account_with_its_source(self):
        # team, rollout, team's leagues, session, user, grants, list grants,
        # sources, the team's current-season leagues (its season and its row,
        # D52), pending invitations (R4-2), join links (R4-8), the league menu
        response = self.get(self.la, self.team_url(), queries=13)
        assert response.status_code == 200
        rows = {r.username: r for r in response.context["grants"]}
        account = rows["X-account"]
        assert account.team_account and account.source == "team_account"
        assert account.revocable
        assert rows["tm"].source == ""
        assert "Teamkonto" in response.content.decode()

    def test_offered_presets_never_include_team_account(self):
        response = self.get(self.la, self.team_url())
        assert [o.key for o in response.context["presets"]] == [
            "TEAM_MANAGER",
            "SCOREKEEPER",
        ]

    # query-assertion-exempt: rule outcome; a grant POST is measured in test_grant_co_admin_is_audited_and_effective_next_request
    def test_league_admin_grants_team_manager_in_current_season(self):
        self.post(
            self.la, self.team_url(self.w.y), {"user": "target", "role": "TEAM_MANAGER"}
        )
        assert Grant.objects.get(user=self.target).team_id == self.w.y.pk

    def test_league_admin_refused_for_team_outside_league(self):
        self.on(self.w.b)
        assert self.get(self.la, self.team_url(self.w.z)).status_code == 403

    # query-assertion-exempt: rule outcomes; page and POST costs are measured in the league and team page tests
    def test_team_manager_grants_co_tm_and_scorekeeper_only_for_own_team(self):
        response = self.get(self.tm, self.team_url())
        assert [o.key for o in response.context["presets"]] == [
            "TEAM_MANAGER",
            "SCOREKEEPER",
        ]
        actions = {o.key for o in response.context["single_actions"]}
        assert "roster.edit" in actions and "team.manage" not in actions
        self.post(self.tm, self.team_url(), {"user": "target", "role": "SCOREKEEPER"})
        assert Grant.objects.get(user=self.target).preset == "SCOREKEEPER"
        assert self.get(self.tm, self.team_url(self.w.y)).status_code == 403

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: rule outcome; the active league must not narrow the scope page
    def test_scope_pages_ignore_another_active_league(self):
        self.on()
        self.client.force_login(self.la)
        session = self.client.session
        session["active_league"] = self.w.b.pk
        session.save()
        pin_request_path_caches()
        assert self.client.get(self.team_url()).status_code == 200
        assert self.client.get(self.league_url()).status_code == 200

    def test_team_account_cannot_manage_people(self):
        # D42: TEAM_ACCOUNT holds no people.manage
        assert self.get(self.account, self.team_url()).status_code == 403

    # query-assertion-exempt: rule outcome; a revoke POST is measured in test_revoke_co_admin_then_last_holder_protected
    def test_team_manager_revokes_team_account(self):
        account = Grant.objects.get(user=self.account)
        self.post(self.tm, self.team_url(), {"revoke": account.pk})
        assert not Grant.objects.filter(pk=account.pk).exists()


class IndexTest(RolesTestBase):
    def test_index_lists_only_scopes_that_are_on(self):
        self.on()
        sa = User.objects.create_user("sa")
        Grant.objects.grant(sa, preset="SYSTEM_ADMIN", by=SYSTEM)
        self.client.force_login(sa)
        pin_request_path_caches()
        # session, user, grants, leagues, rollout rows, the requestable
        # scopes, the associations list, the league menu
        with self.assertNumQueries(9):
            response = self.client.get(reverse("access-people"))
        assert [lg.name for lg in response.context["leagues"]] == ["A"]
        response = self.get(self.tm, reverse("access-people"))
        assert [t.name for t in response.context["teams"]] == ["X"]
        response = self.get(self.la, reverse("access-people"))
        assert [lg.name for lg in response.context["leagues"]] == ["A"]

    def test_index_serves_the_request_form_without_managed_scopes(self):
        self.on()
        response = self.get(self.target, reverse("access-people"))
        assert response.status_code == 200
        assert response.context["manage_roles"] is False
        assert "Recht beantragen" in response.content.decode()
        assert 'id="request-form"' in response.content.decode()
        assert response.context["scopes"]
        set_rollout(league=self.w.a, area="people", mode="shadow")
        assert self.get(self.target, reverse("access-people")).status_code == 403


class IndexSearchTest(RolesTestBase):
    """UI review #3146, LOW 18: the overview is searchable without JS."""

    def setUp(self):
        self.on()

    def test_search_filters_league_and_team_names_case_insensitively(self):
        self.on(self.w.b)
        sa = User.objects.create_user("sa")
        Grant.objects.grant(sa, preset="SYSTEM_ADMIN", by=SYSTEM)
        self.client.force_login(sa)
        pin_request_path_caches()
        # the scopes are loaded as before, filtered in Python; F5 adds the
        # account, team, club and association search queries of a platform
        # manager and the request form asks for the requestable scopes
        with self.assertNumQueries(13):
            response = self.client.get(reverse("access-people"), {"q": "A"})
        assert [lg.name for lg in response.context["leagues"]] == ["A"]
        assert response.context["query"] == "A"
        response = self.get(self.tm, reverse("access-people") + "?q=x")
        assert [t.name for t in response.context["teams"]] == ["X"]

    # query-assertion-exempt: result set only; the search path's query count is pinned in test_a_league_admin_finds_league_teams_by_full_name
    def test_search_matches_a_team_description(self):
        Team.objects.filter(pk=self.w.x.pk).update(description="Munich Spatzen 2")
        response = self.get(self.tm, reverse("access-people") + "?q=spatzen")
        assert [t.pk for t in response.context["teams"]] == [self.w.x.pk]
        assert "Munich Spatzen 2" in response.content.decode()

    # query-assertion-exempt: search outcome; the flat page cost is asserted by queries=13 on the second search in the test
    def test_a_league_admin_finds_league_teams_by_full_name(self):
        # F9: a league admin searches the teams of the league they administer
        Team.objects.filter(pk=self.w.x.pk).update(description="Munich Spatzen 2")
        response = self.get(self.la, reverse("access-people") + "?q=munich")
        assert response.status_code == 200
        assert [t.pk for t in response.context["teams"]] == [self.w.x.pk]
        # session, user, grants, the league, rollout, the reachable scope ids
        # (season/teams/SLT rows + the clubs/people searches), the requestable
        # scopes, the league menu: constant in the number of teams/people
        other = self.get(self.la, reverse("access-people") + "?q=zzz", queries=15)
        assert other.context["teams"] == []

    def test_search_without_a_match_keeps_the_page(self):
        response = self.get(self.tm, reverse("access-people") + "?q=zzz")
        assert response.status_code == 200
        assert response.context["teams"] == []
        body = response.content.decode()
        assert "Nichts gefunden" in body and "zzz" in body
        assert "Alle anzeigen" in body

    def test_search_form_is_a_plain_get_form(self):
        response = self.get(self.tm, reverse("access-people") + "?q=X")
        body = response.content.decode()
        assert 'role="search"' in body and 'method="get"' in body
        assert 'name="q"' in body and 'value="X"' in body
        assert 'for="scope-search"' in body

    def test_search_does_not_bypass_the_scope_decision(self):
        response = self.get(self.target, reverse("access-people") + "?q=a")
        assert response.status_code == 200
        assert response.context["leagues"] == []
        assert response.context["teams"] == []
        assert response.context["clubs"] == []
        assert response.context["people"] == []
        assert 'id="request-form"' in response.content.decode()


class MenuTest(RolesTestBase):
    def items(self, user):
        class Req:
            pass

        request = Req()
        request.user = user
        return AccessMenu().get_menu_items(request)

    def test_absent_while_authz_context_off(self):
        self.on()
        with self.assertNumQueries(0):
            assert self.items(self.la) == []

    @override_settings(AUTHZ_CONTEXT=True)
    def test_absent_while_people_off_or_shadow(self):
        with self.assertNumQueries(1):
            assert self.items(self.la) == []
        set_rollout(league=self.w.a, area="people", mode="shadow")
        assert self.items(self.la) == []

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: who sees the entry; its query cost is measured in test_absent_while_authz_context_off and test_absent_while_people_off_or_shadow
    def test_present_for_managers_when_on(self):
        self.on()
        assert self.items(self.la)[0]["url"] == reverse("access-people")
        assert self.items(self.tm)[0]["name"] == "Rollen-Verwaltung"
        sa = User.objects.create_user("sa")
        Grant.objects.grant(sa, preset="SYSTEM_ADMIN", by=SYSTEM)
        assert self.items(sa)
        assert self.items(self.target) == []
        assert self.items(self.account) == []  # D42: no people.manage

        from django.contrib.auth.models import AnonymousUser

        assert self.items(AnonymousUser()) == []

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: menu label names only
    def test_menu_names_translate(self):
        from django.utils import translation

        self.on()
        with translation.override("en"):
            assert [item["name"] for item in self.items(self.tm)] == ["Role management"]
            assert (
                translation.gettext("access.menu.liga_verwaltung")
                == "League administration"
            )
        with translation.override("de"):
            assert [item["name"] for item in self.items(self.tm)] == [
                "Rollen-Verwaltung"
            ]
            assert (
                translation.gettext("access.menu.liga_verwaltung") == "Liga-Verwaltung"
            )

    @override_settings(AUTHZ_CONTEXT=True)
    def test_absent_for_team_whose_league_is_off(self):
        self.on(self.w.b)
        assert self.items(self.tm) == []


class ServiceTest(RolesTestBase):
    # query-assertion-exempt: the scope type guard raises before any query
    def test_scope_must_be_league_or_team(self):
        with self.assertRaises(TypeError):
            roles.options(Actor(user=self.la), self.w.gd)

    def test_options_for_a_team_outside_every_current_season(self):
        lonely = Team.objects.create(name="W", description="w", location="x")
        with self.assertNumQueries(2):  # grants, the team's current leagues
            presets, actions = roles.options(Actor(user=self.la), lonely)
        assert presets == [] and actions == []


class UrlTest(TestCase):
    # query-assertion-exempt: URL resolution only
    def test_switch_league_keeps_its_path_and_name(self):
        assert reverse("switch-league") == "/access/switch-league/"
        assert resolve("/access/switch-league/").func.view_class is SwitchLeagueView


class ReviewFindingsTest(RolesTestBase):
    """D42 for shared accounts, R66's current-season rule, many holders."""

    def setUp(self):
        self.on()

    # query-assertion-exempt: rule outcomes; a grant POST is measured in test_grant_co_admin_is_audited_and_effective_next_request
    def test_shared_accounts_never_get_people_manage(self):
        team_named = User.objects.create_user("y")  # username == team Y's name
        from gamedays.models import Association

        Association.objects.create(abbr="AFV", name="Verband")
        association = User.objects.create_user("afv")
        for user in (self.account, team_named, association):
            for role in ("TEAM_MANAGER", "people.manage"):
                self.post(
                    self.la, self.team_url(), {"user": user.username, "role": role}
                )
            self.post(
                self.la,
                self.league_url(),
                {"user": user.username, "role": "LEAGUE_ADMIN"},
            )
            assert (
                not Grant.objects.filter(user=user)
                .exclude(preset="TEAM_ACCOUNT")
                .exists()
            ), user.username
        # a role without people.manage is fine for a team account
        self.post(
            self.la, self.team_url(), {"user": "X-account", "role": "SCOREKEEPER"}
        )
        assert Grant.objects.filter(user=self.account, preset="SCOREKEEPER").exists()

    # query-assertion-exempt: the page is measured through self.get(queries=14)
    def test_team_outside_the_league_s_current_season(self):
        from gamedays.models import Season, SeasonLeagueTeam

        # league A registers 2031 with Y only; X last played in A in 2030
        newer = Season.objects.create(name="2031")
        row = SeasonLeagueTeam.objects.create(season=newer, league=self.w.a)
        row.teams.add(self.w.y)
        sa = User.objects.create_user("sa")
        Grant.objects.grant(sa, preset="SYSTEM_ADMIN", by=SYSTEM)
        for grantor in (self.la, sa, self.tm):
            self.client.force_login(grantor)
            pin_request_path_caches()
            response = self.client.get(self.team_url())
            assert response.status_code in (200, 403)
            if response.status_code == 200:
                assert response.context["presets"] == []
                assert not any(r.revocable for r in response.context["grants"])
            self.client.post(self.team_url(), {"user": "target", "role": "SCOREKEEPER"})
        assert not Grant.objects.filter(user=self.target).exists()
        # league, rollout, session, user, grants, list grants, sources,
        # holders, the season's teams, their current leagues, the teams,
        # the teams' role holders, pending invitations (R4-2), the league menu
        response = self.get(self.la, self.league_url(), queries=14)
        assert [t.name for t in response.context["teams"]] == ["Y"]

    # query-assertion-exempt: the page is measured through self.get(queries=14)
    def test_many_co_admins_cost_the_same(self):
        for name in ("c1", "c2", "c3"):
            user = User.objects.create_user(name)
            Grant.objects.grant(user, preset="LEAGUE_ADMIN", league=self.w.a, by=SYSTEM)
        response = self.get(self.la, self.league_url(), queries=14)
        flags = {r.username: r.revocable for r in response.context["grants"]}
        assert flags == {"la": False, "c1": True, "c2": True, "c3": True}

    # query-assertion-exempt: the page is measured through self.get(queries=13)
    def test_source_follows_the_newest_grant(self):
        account = Grant.objects.get(user=self.account)
        Grant.objects.revoke(account, by=SYSTEM)
        Grant.objects.grant(
            self.account, preset="TEAM_ACCOUNT", team=self.w.x, by=SYSTEM
        )
        response = self.get(self.la, self.team_url(), queries=13)
        row = next(r for r in response.context["grants"] if r.username == "X-account")
        assert row.source == ""

    # query-assertion-exempt: the kernel's late refusal is simulated; the revoke POST is measured above
    def test_late_kernel_refusal_on_revoke_is_reported(self):
        from unittest import mock

        from access.policy import DelegationError

        co = Grant.objects.grant(
            self.target, preset="LEAGUE_ADMIN", league=self.w.a, by=self.la
        )[0]
        self.client.force_login(self.la)
        with mock.patch.object(
            Grant.objects, "revoke", side_effect=DelegationError("late")
        ):
            response = self.client.post(
                self.league_url(), {"revoke": co.pk}, follow=True
            )
        assert "Nicht erlaubt" in response.content.decode()
        assert Grant.objects.filter(pk=co.pk).exists()

    # query-assertion-exempt: the kernel's late refusal is simulated; the grant POST is measured above
    def test_late_kernel_refusal_on_grant_is_reported(self):
        from unittest import mock

        from access.policy import DelegationError

        self.client.force_login(self.la)
        with mock.patch.object(
            Grant.objects, "grant", side_effect=DelegationError("late")
        ):
            response = self.client.post(
                self.league_url(), {"user": "target", "role": "game.score"}, follow=True
            )
        assert "Nicht erlaubt" in response.content.decode()

    def test_ambiguous_account_refused(self):
        User.objects.create_user("twin", email="target")  # e-mail equals a username
        with self.assertNumQueries(1):
            with self.assertRaises(roles.RoleError):
                roles.find_user("target")


class MenuEdgeTest(RolesTestBase):
    @override_settings(AUTHZ_CONTEXT=True)
    def test_no_user_and_team_in_a_league_that_is_off(self):
        class Req:
            user = None

        with self.assertNumQueries(0):
            assert AccessMenu().get_menu_items(Req()) == []
        from gamedays.models import SeasonLeagueTeam

        # X also plays in B this season: B's people area is off, so no entry
        SeasonLeagueTeam.objects.get(league=self.w.b).teams.add(self.w.x)
        self.on()
        req = Req()
        req.user = self.tm
        with self.assertNumQueries(3):  # rollout rows, grants, X's leagues
            assert AccessMenu().get_menu_items(req) == []


class RevocableTest(RolesTestBase):
    """Who sees a remove button: the page's mirror of ``check_revoke``."""

    def test_holders_without_the_right_see_none(self):
        pm = User.objects.create_user("pm")
        Grant.objects.grant(pm, action="people.manage", league=self.w.a, by=SYSTEM)
        # grants, list grants, sources, holders
        with self.assertNumQueries(4):
            rows = roles.grants_in(Actor(user=pm), self.w.a)
        flags = {r.username: r.revocable for r in rows}
        # people.manage alone does not remove a league admin; itself: never
        assert flags == {"la": False, "pm": False}
        with self.assertNumQueries(4):
            rows = roles.grants_in(Actor(user=self.tm), self.w.a)
        assert not any(r.revocable for r in rows)

    def test_a_role_without_people_manage_reaches_no_team(self):
        with self.assertNumQueries(1):
            assert not roles.reaches_team(Actor(user=self.account), self.w.x.pk)

    @override_settings(AUTHZ_CONTEXT=True)
    def test_menu_looks_past_a_team_that_is_off(self):
        from gamedays.models import SeasonLeagueTeam

        SeasonLeagueTeam.objects.get(league=self.w.b).teams.add(self.w.x)
        # Make X the first grant by primary key: the menu looks at X (in A
        # and off B) before Y (in A only).
        user = User.objects.create_user("tm_x_first")
        Grant.objects.grant(user, preset="TEAM_MANAGER", team=self.w.x, by=SYSTEM)
        Grant.objects.grant(user, preset="TEAM_MANAGER", team=self.w.y, by=SYSTEM)
        self.on()

        class Req:
            pass

        Req.user = user
        # rollout rows, grants, X's leagues, Y's leagues
        with self.assertNumQueries(4):
            assert AccessMenu().get_menu_items(Req())
        # a league admin of a league whose area is off sees nothing
        b_admin = User.objects.create_user("lb")
        Grant.objects.grant(b_admin, preset="LEAGUE_ADMIN", league=self.w.b, by=SYSTEM)
        Req.user = b_admin
        with self.assertNumQueries(2):  # rollout rows, grants
            assert AccessMenu().get_menu_items(Req()) == []

    @override_settings(AUTHZ_CONTEXT=True)
    def test_menu_stops_at_an_on_team_whose_grant_comes_first(self):
        from gamedays.models import SeasonLeagueTeam

        SeasonLeagueTeam.objects.get(league=self.w.b).teams.add(self.w.x)
        # Y (the team that is on) is first by primary key, so the menu never
        # looks up X's leagues.
        user = User.objects.create_user("tm_y_first")
        Grant.objects.grant(user, preset="TEAM_MANAGER", team=self.w.y, by=SYSTEM)
        Grant.objects.grant(user, preset="TEAM_MANAGER", team=self.w.x, by=SYSTEM)
        self.on()

        class Req:
            pass

        Req.user = user

        # rollout rows, grants, Y's leagues
        with self.assertNumQueries(3):
            assert AccessMenu().get_menu_items(Req())


class RevokeRaceTest(RolesTestBase):
    # query-assertion-exempt: the race is simulated; the revoke POST is measured in test_revoke_co_admin_then_last_holder_protected
    def test_a_grant_revoked_meanwhile_is_a_message_not_a_500(self):
        from unittest import mock

        self.on()
        co = Grant.objects.grant(
            self.target, preset="LEAGUE_ADMIN", league=self.w.a, by=self.la
        )[0]
        self.client.force_login(self.la)
        with mock.patch.object(Grant.objects, "revoke", side_effect=Grant.DoesNotExist):
            response = self.client.post(
                self.league_url(), {"revoke": co.pk}, follow=True
            )
        assert response.status_code == 200
        assert "nicht (mehr)" in response.content.decode()
