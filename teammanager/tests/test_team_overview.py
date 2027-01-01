"""The /teammanager/ overview: teams a user manages or belongs to."""

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from access.models import SYSTEM, Grant
from access.service.rollout import set_rollout
from access.tests.world import World
from gamedays.models import Permissions, UserPermissions, UserProfile
from gamedays.tests.setup_factories.factories import TeamFactory
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from teammanager.overview import _profile_teams


@override_settings(AUTHZ_CONTEXT=True)
class TeamOverviewTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        w = cls.w
        cls.la_a = w.user_with("la-a", preset="LEAGUE_ADMIN", league=w.a).user
        cls.cm_a = w.user_with("cm-a", preset="CLUB_MANAGER", club=w.club_a).user
        cls.tm_x = w.user_with("tm-x", preset="TEAM_MANAGER", team=w.x).user
        cls.sa = w.user_with("sa", preset="SYSTEM_ADMIN").user
        cls.nobody = User.objects.create_user("nobody")
        cls.member = User.objects.create_user("member")
        UserProfile.objects.create(user=cls.member, team=w.x)
        cls.legacy = User.objects.create_user("legacy")
        profile = UserProfile.objects.create(user=cls.legacy, team=w.x)
        permission, _ = Permissions.objects.get_or_create(name="Teammanager")
        UserPermissions.objects.create(permission=permission, user=profile)
        cls.scorekeeper = w.user_with(
            "scorekeeper", preset="SCOREKEEPER", team=w.x
        ).user
        # a team without a league sports a fallback group for system admins
        cls.clubless = TeamFactory(name="Clubless", description="Clubless")
        w.x.club = w.club_a

    def setUp(self):
        pin_request_path_caches()
        set_rollout(league="all", area="all", mode="on")

    def page(self, user, query=""):
        if user is None:
            self.client.logout()
        else:
            self.client.force_login(user)
        pin_request_path_caches()
        return self.client.get(reverse("teammanager") + query)

    def titles(self, response):
        return [group["title"] for group in response.context["groups"]]

    def labels(self, response):
        return {
            row["label"]
            for group in response.context["groups"]
            for row in group["teams"]
        }

    # query-assertion-exempt: access outcome; the page budget is pinned in test_page_query_count_is_flat
    def test_anonymous_is_sent_to_the_login(self):
        response = self.page(None)
        assert response.status_code == 302
        assert response["Location"].startswith(reverse("login"))

    # query-assertion-exempt: rule outcome; the page budget is pinned in test_page_query_count_is_flat
    def test_league_admin_defaults_to_league_groups(self):
        response = self.page(self.la_a)
        assert response.status_code == 200
        assert response.context["group_by"] == "league"
        assert self.titles(response) == ["A"]
        assert self.labels(response) == {"X", "Y"}
        group = response.context["groups"][0]
        assert group["kind"] == "league"
        assert group["roles_url"] == reverse(
            "access-roles-league", kwargs={"pk": self.w.a.pk}
        )
        assert group["dashboard_url"] == reverse(
            "league-gameday-list-and-year-and-league",
            kwargs={"season": 2030, "league": "A"},
        )
        assert group["report_url"] == reverse(
            "matchreport-gameday-list-and-year-and-league",
            kwargs={"season": 2030, "league": "A"},
        )
        row = group["teams"][0]
        assert row["view_url"]
        assert row["edit_url"]
        assert row["history_url"]
        assert row["move_url"]
        assert row["roles_url"] == reverse(
            "access-roles-team", kwargs={"pk": row["team"].pk}
        )
        content = response.content.decode()
        assert "Meine Teams" in content
        assert "Gruppieren nach" in content
        assert 'action="/access/switch-league/"' in content
        assert 'name="league" type="hidden" value="a"' in content
        assert f'name="next" type="hidden" value="{group["dashboard_url"]}"' in content
        assert f'name="next" type="hidden" value="{group["report_url"]}"' in content
        assert f'href="{group["dashboard_url"]}"' not in content
        assert f'href="{group["report_url"]}"' not in content
        assert "Ansehen" not in content
        assert "Team verschieben" in content

    # query-assertion-exempt: rule outcome; the page budget is pinned in test_page_query_count_is_flat
    def test_club_manager_defaults_to_club_groups_with_club_actions(self):
        response = self.page(self.cm_a)
        assert response.status_code == 200
        assert response.context["group_by"] == "club"
        assert self.titles(response) == ["World Club A"]
        group = response.context["groups"][0]
        assert group["kind"] == "club"
        assert group["view_url"] == reverse(
            "club-detail", kwargs={"slug": self.w.club_a.slug}
        )
        assert group["edit_url"] == reverse(
            "club-edit", kwargs={"slug": self.w.club_a.slug}
        )
        assert group["history_url"] == reverse(
            "club-history", kwargs={"slug": self.w.club_a.slug}
        )
        assert group["roles_url"] == reverse(
            "access-roles-club", kwargs={"pk": self.w.club_a.pk}
        )
        assert self.labels(response) == {"X", "Y"}

    # query-assertion-exempt: rule outcome; the page budget is pinned in test_page_query_count_is_flat
    def test_team_manager_sees_only_their_team_in_their_club(self):
        response = self.page(self.tm_x)
        assert response.status_code == 200
        assert response.context["group_by"] == "club"
        assert self.titles(response) == ["World Club A"]
        assert self.labels(response) == {"X"}
        group = response.context["groups"][0]
        assert group["view_url"]
        assert group["edit_url"] == ""
        assert group["history_url"] == ""
        assert group["roles_url"] == ""
        row = group["teams"][0]
        assert row["edit_url"] == reverse(
            "team-edit",
            kwargs={"slug": self.w.club_a.slug, "pk": self.w.x.pk},
        )
        assert row["move_url"] == ""
        assert row["history_url"] == ""
        assert row["roles_url"] == reverse(
            "access-roles-team", kwargs={"pk": self.w.x.pk}
        )

    # query-assertion-exempt: rule outcome; the page budget is pinned in test_page_query_count_is_flat
    def test_league_actions_without_membership_stay_plain_links(self):
        response = self.page(self.member, "?group=league")
        group = response.context["groups"][0]
        content = response.content.decode()
        assert f'href="{group["dashboard_url"]}"' in content
        assert f'value="{group["dashboard_url"]}"' not in content

    # query-assertion-exempt: rule outcome; the page budget is pinned in test_page_query_count_is_flat
    def test_plain_member_sees_their_team_read_only(self):
        response = self.page(self.member)
        assert self.labels(response) == {"X"}
        row = response.context["groups"][0]["teams"][0]
        assert row["view_url"]
        assert row["edit_url"] == ""
        assert row["move_url"] == ""
        assert row["history_url"] == ""
        assert row["roles_url"] == ""

    # query-assertion-exempt: rule outcome; the page budget is pinned in test_page_query_count_is_flat
    def test_legacy_teammanager_keeps_edit_when_the_rosters_area_is_off(self):
        set_rollout(league="all", area="rosters", mode="off")
        response = self.page(self.legacy)
        row = response.context["groups"][0]["teams"][0]
        assert row["edit_url"]

    # query-assertion-exempt: rule outcome; the page budget is pinned in test_page_query_count_is_flat
    def test_system_admin_sees_every_team_grouped_by_league(self):
        response = self.page(self.sa)
        assert response.context["group_by"] == "league"
        assert self.labels(response) == {"X", "Y", "Z", "Clubless"}
        assert "B" in self.titles(response)
        assert "Ohne Liga" in self.titles(response)

    # query-assertion-exempt: rule outcome; the page budget is pinned in test_page_query_count_is_flat
    def test_group_toggle_switches_between_club_and_league(self):
        response = self.page(self.la_a, "?group=club")
        assert response.context["group_by"] == "club"
        assert self.titles(response) == ["World Club A"]
        response = self.page(self.la_a, "?group=invalid")
        assert response.context["group_by"] == "league"
        response = self.page(self.cm_a, "?group=league")
        assert self.titles(response) == ["A"]
        assert response.context["groups"][0]["roles_url"] == ""

    # query-assertion-exempt: rule outcome; the page budget is pinned in test_page_query_count_is_flat
    def test_irrelevant_team_grant_is_ignored(self):
        response = self.page(self.scorekeeper)
        assert response.context["groups"] == []

    # query-assertion-exempt: helper branch outcome; no page budget involved
    def test_club_less_team_gets_a_fallback_group(self):
        from types import SimpleNamespace

        from teammanager.overview import _club_groups

        row = {"team": SimpleNamespace(is_sg=False, club_id=None)}
        groups = _club_groups(None, [row], lambda: False)
        assert [group["title"] for group in groups] == ["Ohne Verein"]
        assert groups[0]["teams"] == [row]

    # query-assertion-exempt: rule outcome; the page budget is pinned in test_page_query_count_is_flat
    def test_empty_state_for_an_account_without_teams(self):
        response = self.page(self.nobody)
        assert response.status_code == 200
        assert response.context["groups"] == []
        assert "Dir sind noch keine Teams" in response.content.decode()

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: rule outcome for the Spielgemeinschaft branch
    def test_sg_team_is_listed_once_under_spielgemeinschaften(self):
        sg = TeamFactory(
            name="SG A/B",
            description="SG A/B",
            is_sg=True,
            category="women",
        )
        sg.sg_clubs.add(self.w.club_a, self.w.club_b)
        from gamedays.models import SeasonLeagueTeam

        row = SeasonLeagueTeam.objects.get(season=self.w.season, league=self.w.a)
        row.teams.add(sg)
        response = self.page(self.cm_a)
        assert "Spielgemeinschaften" in self.titles(response)
        sg_groups = [
            group for group in response.context["groups"] if group["kind"] == "sg"
        ]
        assert len(sg_groups) == 1
        assert [row["label"] for row in sg_groups[0]["teams"]] == ["SG A/B"]
        assert sg_groups[0]["view_url"] == ""
        assert sg_groups[0]["teams"][0]["view_url"]
        assert sg_groups[0]["teams"][0]["edit_url"]

    def test_season_years_helper_handles_empty_override_and_invalid_slug(self):
        from gamedays.models import League, Season, SeasonLeagueTeam
        from league_table.models import LeagueSeasonConfig
        from teammanager.overview import _season_years_by_league

        with self.assertNumQueries(0):
            assert _season_years_by_league(set()) == {}
        spring = Season.objects.create(name="Spring", slug="spring")
        spring_league = League.objects.create(name="Spring League")
        SeasonLeagueTeam.objects.create(season=spring, league=spring_league)
        next_season = Season.objects.create(name="2031", slug="2031")
        LeagueSeasonConfig.objects.create(
            league=self.w.a,
            season=next_season,
            current_for_league=self.w.a.pk,
        )
        with self.assertNumQueries(2):
            years = _season_years_by_league({self.w.a.pk, spring_league.pk})
        assert years == {self.w.a.pk: 2031}

    # query-assertion-exempt: branch outcome with a mock; page budget pinned separately
    def test_profile_teams_without_a_team_or_without_profiles(self):
        user = User.objects.create_user("profile-less")
        assert _profile_teams(user) == (set(), set())
        profile = UserProfile.objects.create(user=user, team=None)
        assert _profile_teams(user) == (set(), set())
        profile.team = self.w.x
        profile.save(update_fields=["team"])
        assert _profile_teams(user) == ({self.w.x.pk}, set())

    # query-assertion-exempt: the page's cost is a flat query count, pinned here
    def test_page_query_count_is_flat(self):
        from gamedays.models import SeasonLeagueTeam, Team

        extra = Team.objects.create(
            name="Extra Team",
            description="Extra Team",
            location="x",
            club=self.w.club_a,
        )
        SeasonLeagueTeam.objects.get(season=self.w.season, league=self.w.a).teams.add(
            extra
        )
        self.client.force_login(self.cm_a)
        pin_request_path_caches()
        self.client.get(reverse("teammanager"))  # warm rollout/path caches
        with self.assertNumQueries(14):
            response = self.client.get(reverse("teammanager"))
        assert response.status_code == 200
        assert "Extra Team" in response.content.decode()

    # query-assertion-exempt: translated page content; the page budget is pinned in test_page_query_count_is_flat
    def test_english_page_has_no_key_fallbacks(self):
        self.client.force_login(self.cm_a)
        response = self.client.get(reverse("teammanager"), HTTP_ACCEPT_LANGUAGE="en")
        content = response.content.decode()
        assert "My teams" in content
        assert "teammanager.overview." not in content

    # query-assertion-exempt: link presence; the page budget is pinned in test_page_query_count_is_flat
    def test_signed_in_overview_links_to_flagfun(self):
        response = self.page(self.member)
        assert f'href="{reverse("flagfun-index")}"' in response.content.decode()
        assert "Flag & Fun" in response.content.decode()
