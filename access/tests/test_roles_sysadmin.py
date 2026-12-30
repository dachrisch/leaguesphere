"""F5 (#3475): SYSTEM_ADMIN grant management — Plattform page, per-user grants,
league persons list and the person search on the role index."""

from django.contrib.auth.models import User
from django.test import override_settings
from django.urls import reverse

from access.models import SYSTEM, Grant, RoleAudit
from access.service.rollout import set_rollout
from access.tests.test_roles import RolesTestBase
from gamedays.models import Club, League, SeasonLeagueTeam, Team
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


@override_settings(AUTHZ_CONTEXT=True)
class SysadminBase(RolesTestBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.sa = User.objects.create_user("sa", email="sa@example.org")
        Grant.objects.grant(cls.sa, preset="SYSTEM_ADMIN", by=SYSTEM)

    def setUp(self):
        self.on()

    def platform_url(self):
        return reverse("access-roles-platform")

    def user_url(self, user, league=None):
        url = reverse("access-roles-user", kwargs={"pk": user.pk})
        if league is not None:
            url += f"?league={league.pk}"
        return url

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


class PlatformPageTest(SysadminBase):
    # query-assertion-exempt: page content outcome; the query budget is pinned in test_platform_page_cost_is_constant
    def test_platform_page_lists_sys_grants_for_a_system_admin(self):
        Grant.objects.grant(self.target, preset="OFFICIALS_COORDINATOR", by=SYSTEM)
        page = self.get(self.sa, self.platform_url())
        assert page.status_code == 200
        rows = {r.username: r for r in page.context["grants"]}
        assert rows["target"].label == "Schiedsrichter-Koordination"
        assert rows["sa"].label == "Systemadmin"
        assert not rows["sa"].revocable
        assert rows["target"].revocable
        body = page.content.decode()
        assert "Plattform" in body and "Schiedsrichter-Koordination" in body
        # the listed person links to their access profile
        assert f'href="{self.user_url(self.target)}"' in body
        assert f'data-grant="{rows["target"].pk}"' in body

    # query-assertion-exempt: rule outcomes; page bytes are checked above, the query budget in the cost test
    def test_platform_page_gate(self):
        # anonymous -> login; league admin and plain user -> 403; area off -> 403
        url = self.platform_url()
        assert self.client.get(url).status_code == 302
        assert "/login/" in self.client.get(url)["Location"]
        assert self.get(self.la, url).status_code == 403
        assert self.get(self.target, url).status_code == 403
        set_rollout(league=self.w.a, area="people", mode="off")
        self.client.force_login(self.sa)
        assert self.client.get(url).status_code == 403

    def test_platform_page_cost_is_constant(self):
        url = self.platform_url()
        self.get(self.sa, url)  # warm the rollouts/team caches
        with self.assertNumQueries(8):
            first = self.client.get(url)
        assert first.status_code == 200
        for i in range(5):
            Grant.objects.grant(
                User.objects.create_user(f"oc{i}"),
                preset="OFFICIALS_COORDINATOR",
                by=SYSTEM,
            )
        # session, user, grants, rollout, sys grants, sources, the menu
        with self.assertNumQueries(8):
            second = self.client.get(url)
        assert second.status_code == 200

    # query-assertion-exempt: rule outcome; a grant POST is measured in the cost test
    def test_platform_grant_and_revoke_are_audited(self):
        response = self.post(
            self.sa,
            self.platform_url(),
            {"user": "target", "role": "OFFICIALS_COORDINATOR"},
        )
        assert response.status_code == 303
        grant = Grant.objects.get(user=self.target, preset="OFFICIALS_COORDINATOR")
        assert grant.scope_key == "sys"
        audit = RoleAudit.objects.get(subject=self.target, change=RoleAudit.GRANT)
        assert audit.actor_id == self.sa.pk
        # duplicate and non-offered inputs are refused
        response = self.post(
            self.sa,
            self.platform_url(),
            {"user": "target", "role": "OFFICIALS_COORDINATOR"},
        )
        assert response.status_code == 303
        assert Grant.objects.filter(user=self.target).count() == 1
        for data in (
            {"user": "target", "role": "SYSTEM_ADMIN"},
            {"user": "target", "role": "LEAGUE_ADMIN"},
            {"user": "sa", "role": "OFFICIALS_COORDINATOR"},
            {"user": "nobody", "role": "OFFICIALS_COORDINATOR"},
            {"user": "", "role": "OFFICIALS_COORDINATOR"},
        ):
            self.post(self.sa, self.platform_url(), data)
        assert not Grant.objects.filter(user=self.target).exclude(pk=grant.pk).exists()
        assert (
            not Grant.objects.filter(user=self.sa)
            .exclude(preset="SYSTEM_ADMIN")
            .exists()
        )
        # revoke it again (audited)
        response = self.post(self.sa, self.platform_url(), {"revoke": grant.pk})
        assert response.status_code == 303
        assert not Grant.objects.filter(pk=grant.pk).exists()
        assert RoleAudit.objects.filter(
            subject=self.target, change=RoleAudit.REVOKE, actor_id=self.sa.pk
        ).exists()

    # query-assertion-exempt: rule outcomes; the rows are checked in the listing test
    def test_platform_page_protects_system_admin_and_own_rows(self):
        own = Grant.objects.get(user=self.sa)
        response = self.post(self.sa, self.platform_url(), {"revoke": own.pk})
        assert response.status_code == 303
        assert Grant.objects.filter(pk=own.pk).exists()
        page = self.get(self.sa, self.platform_url())
        reasons = {r.username: r.revoke_reason for r in page.context["grants"]}
        assert (
            reasons["sa"]
            == "Eigene Rolle - eine andere Person mit Rollenverwaltung kann sie entfernen."
        )
        other = User.objects.create_user("sa2")
        grant = Grant.objects.grant(other, preset="SYSTEM_ADMIN", by=SYSTEM)[0]
        page = self.get(self.sa, self.platform_url())
        row = next(r for r in page.context["grants"] if r.pk == grant.pk)
        assert not row.revocable
        assert "Seed oder Konsole" in row.revoke_reason
        self.post(self.sa, self.platform_url(), {"revoke": grant.pk})
        assert Grant.objects.filter(pk=grant.pk).exists()
        # a grant of another scope or a bad pk is refused on this page
        team_grant = Grant.objects.get(user=self.tm)
        self.post(self.sa, self.platform_url(), {"revoke": team_grant.pk})
        self.post(self.sa, self.platform_url(), {"revoke": "x"})
        assert Grant.objects.filter(pk=team_grant.pk).exists()


class UserPageTest(SysadminBase):
    def grant_fixture(self):
        Grant.objects.grant(self.target, preset="OFFICIALS_COORDINATOR", by=SYSTEM)
        Grant.objects.grant(
            self.target, preset="SCOREKEEPER", team=self.w.x, by=self.sa
        )
        Grant.objects.grant(
            self.target, action="roster.read", team=self.w.z, by=self.sa
        )
        Grant.objects.grant(
            self.target, preset="LEAGUE_ADMIN", league=self.w.b, by=SYSTEM
        )

    def test_user_page_lists_every_grant_across_scopes(self):
        self.grant_fixture()
        page = self.get(self.sa, self.user_url(self.target))
        assert page.status_code == 200
        rows = page.context["grants"]
        assert {(r.scope_kind, r.scope_name, r.label) for r in rows} == {
            ("platform", "Plattform", "Schiedsrichter-Koordination"),
            ("team", "X", "Scorecard Bediener"),
            ("team", "Z", "Kader ansehen"),
            ("league", "B", "Liga-Admin"),
        }
        team_row = next(r for r in rows if r.key == "SCOREKEEPER")
        assert team_row.scope_id == self.w.x.pk
        assert team_row.granted_by == "sa"
        assert team_row.created_at is not None
        body = page.content.decode()
        assert "Rollen von target" in body and "Schiedsrichter-Koordination" in body
        assert "Munich" not in body
        # a system admin may grant in every scope type (incl. team and club)
        types = {entry["key"] for entry in page.context["grant_catalog"]}
        assert {"league", "team", "club", "platform"} <= types

    # query-assertion-exempt: filter outcome; page bytes are checked in the listing test
    def test_user_page_filters_by_league(self):
        self.grant_fixture()
        page = self.get(self.sa, self.user_url(self.target, self.w.b))
        assert page.status_code == 200
        assert {(r.scope_kind, r.scope_name) for r in page.context["grants"]} == {
            ("league", "B"),
            ("team", "Z"),
        }
        assert page.context["league"].pk == self.w.b.pk

    # query-assertion-exempt: rule outcomes; the page budget is checked in the cost test
    def test_user_page_gate(self):
        url = self.user_url(self.target)
        assert self.client.get(url).status_code == 302
        # a league admin holds people.manage too and may open the page (scoped)
        assert self.get(self.la, url).status_code == 200
        assert self.get(self.target, url).status_code == 403
        assert (
            self.get(self.sa, self.user_url(User.objects.create_user("x"))).status_code
            == 200
        )

    def test_user_page_cost_is_constant(self):
        Grant.objects.grant(
            self.target, preset="SCOREKEEPER", team=self.w.x, by=self.sa
        )
        url = self.user_url(self.target)
        self.get(self.sa, url)  # warm the rollouts
        with self.assertNumQueries(17):
            first = self.client.get(url)
        assert first.status_code == 200
        for i in range(5):
            Grant.objects.grant(
                User.objects.create_user(f"extra{i}"),
                preset="SCOREKEEPER",
                team=self.w.x,
                by=self.sa,
            )
            Grant.objects.grant(
                self.target, preset="SCOREKEEPER", team=self.w.z, by=self.sa
            )
        # session, user, grants (sa), the target, every target grant, sources,
        # the scopes' names (league/club/team), the grant catalog (leagues,
        # teams + their batched seasons, clubs), the menu
        with self.assertNumQueries(17):
            second = self.client.get(url)
        assert second.status_code == 200

    # query-assertion-exempt: rule outcomes; the page budget is checked in the cost test
    def test_user_page_revokes_a_team_grant_and_audits_it(self):
        self.grant_fixture()
        grant = Grant.objects.get(user=self.target, preset="SCOREKEEPER")
        response = self.post(self.sa, self.user_url(self.target), {"revoke": grant.pk})
        assert response.status_code == 303
        assert not Grant.objects.filter(pk=grant.pk).exists()
        assert RoleAudit.objects.filter(
            subject=self.target, change=RoleAudit.REVOKE, actor_id=self.sa.pk
        ).exists()
        # a grant of another account cannot be revoked through this page
        other = Grant.objects.get(user=self.tm)
        self.post(self.sa, self.user_url(self.target), {"revoke": other.pk})
        assert Grant.objects.filter(pk=other.pk).exists()

    # query-assertion-exempt: rule outcomes; the rows are checked in the listing test
    def test_user_page_protects_last_people_manager_and_system_admin(self):
        self.grant_fixture()
        Grant.objects.grant(self.sa, preset="OFFICIALS_COORDINATOR", by=SYSTEM)
        last = Grant.objects.get(user=self.target, preset="LEAGUE_ADMIN")
        own = Grant.objects.get(user=self.sa, preset="SYSTEM_ADMIN")
        page = self.get(self.sa, self.user_url(self.target))
        row = next(r for r in page.context["grants"] if r.pk == last.pk)
        assert not row.revocable
        assert row.revoke_reason
        self.post(self.sa, self.user_url(self.target), {"revoke": last.pk})
        assert Grant.objects.filter(pk=last.pk).exists()
        self.post(self.sa, self.user_url(self.sa), {"revoke": own.pk})
        assert Grant.objects.filter(pk=own.pk).exists()
        # a co-admin may be removed
        co = Grant.objects.grant(
            self.target, preset="LEAGUE_ADMIN", league=self.w.a, by=SYSTEM
        )[0]
        page = self.get(self.sa, self.user_url(self.target))
        assert next(r for r in page.context["grants"] if r.pk == co.pk).revocable
        self.post(self.sa, self.user_url(self.target), {"revoke": co.pk})
        assert not Grant.objects.filter(pk=co.pk).exists()


class LeaguePeopleTest(SysadminBase):
    # query-assertion-exempt: page content outcome; the query budget is pinned in test_league_people_cost_is_constant
    def test_league_page_lists_people_with_grants_in_the_league(self):
        Grant.objects.grant(self.target, preset="SCOREKEEPER", team=self.w.x, by=SYSTEM)
        Grant.objects.grant(
            User.objects.create_user("other"),
            preset="SCOREKEEPER",
            team=self.w.z,
            by=SYSTEM,
        )
        page = self.get(self.sa, self.league_url())
        assert page.status_code == 200
        people = {p.username: p for p in page.context["league_people"]}
        assert set(people) == {"la", "tm", "target", "X-account"}
        assert people["target"].count == 1
        assert "Scorecard Bediener" in people["target"].labels
        assert people["la"].count == 1 and "Liga-Admin" in people["la"].labels
        assert "tm" in people and "X-account" in people
        body = page.content.decode()
        assert "Personen in dieser Liga" in body
        assert self.user_url(self.target, self.w.a) in body

    # query-assertion-exempt: rule outcome; the page cost is measured in the cost test
    def test_league_page_section_is_sysadmin_only(self):
        page = self.get(self.la, self.league_url())
        assert page.status_code == 200
        assert page.context["league_people"] == []
        assert "Personen in dieser Liga" not in page.content.decode()

    def test_league_people_cost_is_constant(self):
        url = self.league_url()
        self.get(self.sa, url)  # warm caches
        with self.assertNumQueries(19):
            first = self.client.get(url)
        assert first.status_code == 200
        for i in range(5):
            Grant.objects.grant(
                User.objects.create_user(f"lp{i}"),
                preset="SCOREKEEPER",
                team=self.w.y,
                by=SYSTEM,
            )
        # session, user, grants, rollout, the scope's grants/sources/holders,
        # the season/teams/SLT rows, the holders' counts, invitations, the
        # league's people (grants), the menu
        with self.assertNumQueries(19):
            second = self.client.get(url)
        assert second.status_code == 200


class IndexPeopleTest(SysadminBase):
    def test_index_shows_platform_entry_and_people_search(self):
        page = self.get(self.sa, reverse("access-people"))
        assert page.context["platform"] is True
        body = page.content.decode()
        assert self.platform_url() in body
        page = self.get(self.sa, reverse("access-people") + "?q=target")
        assert [u.pk for u in page.context["people"]] == [self.target.pk]
        assert self.user_url(self.target) in page.content.decode()
        page = self.get(self.sa, reverse("access-people") + "?q=t@example.org")
        assert self.target.pk in [u.pk for u in page.context["people"]]

    # query-assertion-exempt: template link markup only
    def test_team_page_links_people_to_their_access_profile_for_system_admin(self):
        team_url = reverse("access-roles-team", kwargs={"pk": self.w.x.pk})
        page = self.get(self.sa, team_url)
        body = page.content.decode()
        assert page.context["link_users"] is True
        assert self.user_url(self.tm) in body
        assert self.user_url(self.account) in body
        # a league admin also gets the links (the user page is scoped for them)
        page = self.get(self.la, team_url)
        body = page.content.decode()
        assert page.context["link_users"] is True
        assert self.user_url(self.tm) in body
        assert self.tm.username in body

    # query-assertion-exempt: role outcome; the search bytes are checked above
    def test_index_search_for_others_has_no_people(self):
        page = self.get(self.tm, reverse("access-people") + "?q=target")
        assert page.context["platform"] is False
        assert page.context["people"] == []
        assert self.platform_url() not in page.content.decode()

    # query-assertion-exempt: result sets; the search cost is pinned in test_index_team_search_cost_is_constant
    def test_index_search_finds_teams_as_system_admin(self):
        Team.objects.filter(pk=self.w.x.pk).update(description="Munich Spatzen 2")
        # a team outside every current season is not offered (its page would refuse)
        Team.objects.create(name="Old Spatzen", description="Old Spatzen", location="x")
        page = self.get(self.sa, reverse("access-people") + "?q=spatzen")
        assert [t.pk for t in page.context["teams"]] == [self.w.x.pk]
        body = page.content.decode()
        assert self.team_url(self.w.x) in body
        # the team is shown by its full name (description), not its short name
        assert "Munich Spatzen 2" in body
        assert f">{self.w.x.name}<" not in body
        page = self.get(self.sa, reverse("access-people") + "?q=munich")
        assert [t.pk for t in page.context["teams"]] == [self.w.x.pk]
        body = page.content.decode()
        assert "Old Spatzen" not in body

    def team_url(self, team):
        return reverse("access-roles-team", kwargs={"pk": team.pk})

    def test_index_team_search_cost_is_constant(self):
        Team.objects.filter(pk=self.w.x.pk).update(description="Munich Spatzen 2")
        url = reverse("access-people") + "?q=spatzen"
        self.get(self.sa, url)  # warm the rollout/path caches
        pin_request_path_caches()
        with self.assertNumQueries(14):
            first = self.client.get(url)
        assert first.status_code == 200
        for i in range(5):
            Team.objects.create(
                name=f"Neu Spatzen {i}",
                description=f"Neu Spatzen {i}",
                location="x",
            )
        # session, user, grants, leagues, rollout, candidates, the two batched
        # season lookups, the account and club searches, the requestable
        # scopes, the menu: constant in the number of matching teams
        with self.assertNumQueries(14):
            second = self.client.get(url)
        assert second.status_code == 200


class ScopedManagerTest(SysadminBase):
    """F5 follow-up: a league admin searches and manages within their reach."""

    def seed(self):
        Team.objects.filter(pk=self.w.x.pk).update(description="Munich Spatzen 2")
        Club.objects.filter(pk=self.w.club_a.pk).update(name="Munich Spatzen e.V.")
        Grant.objects.grant(
            self.target, preset="SCOREKEEPER", team=self.w.x, by=self.sa
        )
        outsider = User.objects.create_user("outsider", email="outside@example.org")
        Grant.objects.grant(outsider, preset="SCOREKEEPER", team=self.w.z, by=self.sa)
        return outsider

    # query-assertion-exempt: result set only; current pages pin their own budgets
    def test_index_search_finds_clubs_as_system_admin(self):
        Club.objects.filter(pk=self.w.club_a.pk).update(name="Munich Spatzen e.V.")
        page = self.get(self.sa, reverse("access-people") + "?q=munich")
        assert [c.pk for c in page.context["clubs"]] == [self.w.club_a.pk]
        body = page.content.decode()
        assert "Munich Spatzen e.V." in body
        assert reverse("access-roles-club", kwargs={"pk": self.w.club_a.pk}) in body

    # query-assertion-exempt: result sets only; the search path pins its budget in test_roles
    def test_league_admin_search_is_restricted_to_reachable_scopes_and_people(self):
        outsider = self.seed()
        page = self.get(self.la, reverse("access-people") + "?q=munich")
        assert [t.pk for t in page.context["teams"]] == [self.w.x.pk]
        assert [c.pk for c in page.context["clubs"]] == [self.w.club_a.pk]
        body = page.content.decode()
        assert "Munich Spatzen 2" in body and "Munich Spatzen e.V." in body
        # a person with a grant in reach is found; one only in another league is not
        found = self.get(self.la, reverse("access-people") + "?q=target")
        assert [u.pk for u in found.context["people"]] == [self.target.pk]
        hidden = self.get(self.la, reverse("access-people") + "?q=outside")
        assert hidden.context["people"] == []
        seen = self.get(self.sa, reverse("access-people") + "?q=outside")
        assert [u.pk for u in seen.context["people"]] == [outsider.pk]

    # query-assertion-exempt: visible rows outcome; the page budget is pinned in test_roles_sysadmin
    def test_user_page_shows_only_reachable_grants_for_league_admin(self):
        Grant.objects.grant(self.target, preset="OFFICIALS_COORDINATOR", by=SYSTEM)
        Grant.objects.grant(
            self.target, preset="LEAGUE_ADMIN", league=self.w.b, by=SYSTEM
        )
        Grant.objects.grant(
            self.target, preset="SCOREKEEPER", team=self.w.x, by=self.sa
        )
        Grant.objects.grant(
            self.target, preset="SCOREKEEPER", team=self.w.z, by=self.sa
        )
        Grant.objects.grant(
            self.target, preset="CLUB_MANAGER", club=self.w.club_a, by=SYSTEM
        )
        Grant.objects.grant(
            self.target, preset="CLUB_MANAGER", club=self.w.club_b, by=SYSTEM
        )
        page = self.get(self.la, self.user_url(self.target))
        assert page.status_code == 200
        seen = {(r.scope_kind, r.scope_id) for r in page.context["grants"]}
        assert seen == {("team", self.w.x.pk), ("club", self.w.club_a.pk)}
        assert page.context["can_impersonate"] is False
        body = page.content.decode()
        assert self.user_url(self.target) in body
        assert "Rollen-Verwaltung" in body

    # query-assertion-exempt: rule outcomes and the three-step form state
    def test_league_admin_revokes_and_grants_on_the_user_page(self):
        self.seed()
        in_reach = Grant.objects.get(user=self.target, team=self.w.x)
        out_of_reach = Grant.objects.grant(
            self.target, preset="SCOREKEEPER", team=self.w.z, by=SYSTEM
        )[0]
        url = self.user_url(self.target)
        page = self.get(self.la, url)
        # three-step selection: type (league/team/club), then concrete scope
        catalog = {entry["key"]: entry for entry in page.context["grant_catalog"]}
        assert list(catalog) == ["league", "team", "club"]
        assert [s["key"] for s in catalog["league"]["scopes"]] == [
            f"league:{self.w.a.pk}"
        ]
        assert {s["key"] for s in catalog["team"]["scopes"]} == {
            f"team:{self.w.x.pk}",
            f"team:{self.w.y.pk}",
        }
        assert [s["key"] for s in catalog["club"]["scopes"]] == [
            f"club:{self.w.club_a.pk}"
        ]
        assert page.context["selected_grant_type"] == "league"
        assert page.context["selected_grant_scope"] == ""
        assert page.context["grant_role_options"] == []
        # pick the team type, then a concrete team -> its roles
        teams = self.get(self.la, url + "?grant_type=team")
        assert [s["key"] for s in teams.context["grant_scopes_for_type"]] == [
            f"team:{self.w.x.pk}",
            f"team:{self.w.y.pk}",
        ]
        assert teams.context["grant_role_options"] == []
        chosen = self.get(
            self.la, url + f"?grant_type=team&grant_scope=team:{self.w.x.pk}"
        )
        keys = [option.key for option in chosen.context["grant_role_options"]]
        assert "SCOREKEEPER" in keys and "TEAM_MANAGER" in keys
        assert "LEAGUE_ADMIN" not in keys
        chosen_body = chosen.content.decode()
        assert f'name="grant_scope" value="team:{self.w.x.pk}"' in chosen_body
        # single rights live in the "Erweitert" optgroup of the role select
        preset_keys = [option.key for option in chosen.context["grant_role_presets"]]
        action_keys = [option.key for option in chosen.context["grant_role_actions"]]
        assert "SCOREKEEPER" in preset_keys and "TEAM_MANAGER" in preset_keys
        assert "game.score" not in preset_keys and "game.score" in action_keys
        assert '<optgroup label="Erweitert: ein einzelnes Recht">' in chosen_body
        # the concrete scope picker is one Select2 autocomplete (team-picker look)
        assert 'data-autocomplete-light-function="select2"' in chosen_body
        assert 'id="grant-scope"' in chosen_body
        assert 'name="grant_scope"' in chosen_body
        assert "autocomplete_light/select2" in chosen_body
        assert 'id="grant-scope-search"' not in chosen_body
        assert "grant-scope-options" not in chosen_body
        assert 'size="8"' not in chosen_body
        assert f'<option value="team:{self.w.x.pk}" selected>' in chosen_body
        # the league scope offers league roles only
        league = self.get(
            self.la, url + f"?grant_type=league&grant_scope=league:{self.w.a.pk}"
        )
        league_keys = [option.key for option in league.context["grant_role_options"]]
        assert "LEAGUE_ADMIN" in league_keys and "game.score" in league_keys
        assert (
            "SYSTEM_ADMIN" not in league_keys
            and "OFFICIALS_COORDINATOR" not in league_keys
        )
        # revoke a reachable grant
        response = self.post(self.la, url, {"revoke": in_reach.pk})
        assert response.status_code == 303
        assert not Grant.objects.filter(pk=in_reach.pk).exists()
        # an unreachable grant is refused
        self.post(self.la, url, {"revoke": out_of_reach.pk})
        assert Grant.objects.filter(pk=out_of_reach.pk).exists()
        # grant via the three-step fields: a team role and a league role
        response = self.post(
            self.la,
            url,
            {"grant_scope": f"team:{self.w.x.pk}", "grant_role": "SCOREKEEPER"},
        )
        assert response.status_code == 303
        team_grant = Grant.objects.get(
            user=self.target, preset="SCOREKEEPER", team=self.w.x
        )
        response = self.post(
            self.la,
            url,
            {"grant_scope": f"league:{self.w.a.pk}", "grant_role": "LEAGUE_ADMIN"},
        )
        assert response.status_code == 303
        grant = Grant.objects.get(
            user=self.target, preset="LEAGUE_ADMIN", league=self.w.a
        )
        assert RoleAudit.objects.filter(
            subject=self.target, change=RoleAudit.GRANT, actor=self.la
        ).exists()
        # the old grant=scope|role value still posts
        response = self.post(
            self.la,
            url,
            {"grant": f"club:{self.w.club_a.pk}|CLUB_MANAGER"},
        )
        assert response.status_code == 303
        assert Grant.objects.filter(
            user=self.target, preset="CLUB_MANAGER", club=self.w.club_a
        ).exists()
        # out-of-reach scopes and non-offered roles are refused
        for value in (
            f"league:{self.w.b.pk}|LEAGUE_ADMIN",
            "platform|OFFICIALS_COORDINATOR",
            f"league:{self.w.a.pk}|SYSTEM_ADMIN",
            f"team:{self.w.z.pk}|SCOREKEEPER",
            f"league:{self.w.a.pk}|does.not.exist",
            "nonsense",
        ):
            self.post(self.la, url, {"grant": value})
        assert not Grant.objects.filter(user=self.target, league=self.w.b).exists()
        assert not Grant.objects.filter(
            user=self.target, preset="OFFICIALS_COORDINATOR"
        ).exists()
        assert Grant.objects.get(pk=grant.pk) and Grant.objects.get(pk=team_grant.pk)

    # query-assertion-exempt: result rows only; the page budget is pinned in test_roles
    def test_league_page_links_roles_to_user_profiles_for_league_admin(self):
        Grant.objects.grant(
            self.target, preset="LEAGUE_ADMIN", league=self.w.a, by=SYSTEM
        )
        page = self.get(self.la, self.league_url())
        body = page.content.decode()
        assert page.context["link_users"] is True
        assert self.user_url(self.target) in body
        assert self.user_url(self.la) in body
