"""``/league-admin/``: the league configuration surface (R4-3).

A league admin of A opens the site, sees and edits only A's rows, and reaches
nothing of B's. The site gate is the `people` area; each model write follows
its own action's area. Shared rulesets stay read-only (editing one copies it),
the D10 current-season override is forward only, and the D31 cross-league
guards hold on SLT, eligibility and team relationships. ``/admin/`` stays the
system admin's surface.
"""

from django.contrib.auth.models import User
from django.forms.models import model_to_dict
from django.test import TestCase, override_settings
from django.urls import reverse

from access import actions as catalogue
from access.menu import AccessMenu
from access.models import SYSTEM, Grant
from access.service.rollout import set_rollout
from access.tests.world import World
from gamedays.models import Gameinfo, League, Season, SeasonLeagueTeam, Team
from gamedays.service.season import current_season
from league_table.models import (
    LeagueGroup,
    LeagueRuleset,
    LeagueRulesetTieBreak,
    LeagueSeasonConfig,
    OverrideOfficialGamedaySetting,
    TeamPointAdjustments,
    TieBreakStep,
)
from passcheck.models import EligibilityRule, TeamRelationship
from roster.models import Player, Playerlist

ADMIN_AREAS = ("people", "gamedays")


def ruleset_post(ruleset, **overrides):
    """A complete change-form POST, with the inline formset's management data."""
    data = {
        key: ("" if value is None else value)
        for key, value in model_to_dict(ruleset).items()
    }
    data.update(
        {
            "leaguerulesettiebreak_set-TOTAL_FORMS": "0",
            "leaguerulesettiebreak_set-INITIAL_FORMS": "0",
            "leaguerulesettiebreak_set-MIN_NUM_FORMS": "0",
            "leaguerulesettiebreak_set-MAX_NUM_FORMS": "1000",
        }
    )
    data.update(overrides)
    return data


class LeagueAdminBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.la = User.objects.create_user("la-a")
        Grant.objects.grant(cls.la, preset="LEAGUE_ADMIN", league=cls.w.a, by=SYSTEM)
        cls.la_b = User.objects.create_user("la-b")
        Grant.objects.grant(cls.la_b, preset="LEAGUE_ADMIN", league=cls.w.b, by=SYSTEM)
        cls.staff = User.objects.create_user("staff", is_staff=True)
        cls.system = User.objects.create_user("sys")
        Grant.objects.grant(cls.system, preset="SYSTEM_ADMIN", by=SYSTEM)

    def on(self, league=None, areas=ADMIN_AREAS):
        for area in areas:
            set_rollout(league=league or self.w.a, area=area, mode="on")

    def sa(self, user=None):
        self.client.force_login(user or self.la)


@override_settings(AUTHZ_CONTEXT=True)
class SiteAccessTest(LeagueAdminBase):
    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_league_admin_without_is_staff_opens_the_site(self):
        self.on()
        self.sa()
        response = self.client.get(reverse("access:league-admin"))
        assert response.status_code == 200
        assert not self.la.is_staff

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_nothing_opens_with_the_people_area_off(self):
        self.on(areas=("gamedays",))
        self.sa()
        response = self.client.get(reverse("access:league-admin"))
        assert response.status_code == 302  # the admin login page
        assert "/league-admin/login/" in response["Location"]

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_nothing_opens_without_authz_context(self):
        self.on()
        with override_settings(AUTHZ_CONTEXT=False):
            self.sa()
            response = self.client.get(reverse("access:league-admin"))
        assert response.status_code == 302

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_staff_user_without_a_league_grant_stays_out(self):
        self.on()
        self.sa(self.staff)
        response = self.client.get(reverse("access:league-admin"))
        assert response.status_code == 302

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_league_admin_without_is_staff_logs_in_here(self):
        self.on()
        user = User.objects.create_user("la-login", password="pw-12345")
        Grant.objects.grant(user, preset="LEAGUE_ADMIN", league=self.w.a, by=SYSTEM)
        response = self.client.post(
            reverse("access:login"),
            {"username": "la-login", "password": "pw-12345"},
        )
        assert response.status_code == 302
        assert self.client.get(reverse("access:league-admin")).status_code == 200

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_an_inactive_league_admin_stays_out(self):
        self.on()
        self.la.is_active = False
        self.la.save(update_fields=["is_active"])
        self.sa()
        response = self.client.get(reverse("access:league-admin"))
        assert response.status_code == 302

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_league_admin_cannot_open_the_django_admin(self):
        self.on()
        self.sa()
        response = self.client.get("/admin/")
        assert response.status_code == 302
        assert "/admin/login/" in response["Location"]

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_people_on_gamedays_off_opens_the_site_but_refuses_edits(self):
        self.on(areas=("people",))
        group = LeagueGroup.objects.create(
            league=self.w.a, season=self.w.season, name="A-Gruppe"
        )
        self.sa()
        index = self.client.get(reverse("access:league-admin"))
        assert index.status_code == 200
        change = self.client.get(
            reverse("access:league_table_leaguegroup_change", args=[group.pk])
        )
        assert change.status_code == 200  # read-only, no save button
        assert not change.context["has_change_permission"]
        response = self.client.post(
            reverse("access:league_table_leaguegroup_change", args=[group.pk]),
            {"league": self.w.a.pk, "season": self.w.season.pk, "name": "Neu"},
        )
        assert response.status_code == 403
        group.refresh_from_db()
        assert group.name == "A-Gruppe"

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_the_admin_link_is_reversible_and_mounted(self):
        assert reverse("access:league-admin") == "/league-admin/"


@override_settings(AUTHZ_CONTEXT=True)
class MenuTest(LeagueAdminBase):
    class Req:
        pass

    def entry(self, user):
        request = self.Req()
        request.user = user
        return [
            item
            for item in AccessMenu().get_menu_items(request)
            if item["name"] == "Liga-Verwaltung"
        ]

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_league_admin_sees_the_entry_while_people_is_on(self):
        self.on(areas=("people",))
        items = self.entry(self.la)
        assert [item["url"] for item in items] == ["/league-admin/"]

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_nobody_sees_it_while_people_is_off(self):
        self.on(areas=("gamedays",))
        assert self.entry(self.la) == []

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_nobody_sees_it_while_authz_context_is_off(self):
        self.on(areas=("people",))
        with override_settings(AUTHZ_CONTEXT=False):
            assert self.entry(self.la) == []


@override_settings(AUTHZ_CONTEXT=True)
class TenantRowsTest(LeagueAdminBase):
    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_league_admin_lists_only_their_league(self):
        self.on()
        LeagueGroup.objects.create(
            league=self.w.a, season=self.w.season, name="A-Gruppe"
        )
        LeagueGroup.objects.create(
            league=self.w.b, season=self.w.season, name="B-Gruppe"
        )
        self.sa()
        response = self.client.get(
            reverse("access:league_table_leaguegroup_changelist")
        )
        assert response.status_code == 200
        rows = list(response.context["cl"].result_list)
        assert [row.league_id for row in rows] == [self.w.a.pk]

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_league_admin_cannot_reach_another_leagues_row(self):
        self.on()
        foreign = LeagueGroup.objects.create(
            league=self.w.b, season=self.w.season, name="B-Gruppe"
        )
        self.sa()
        response = self.client.get(
            reverse("access:league_table_leaguegroup_change", args=[foreign.pk])
        )
        # the admin's own "object is gone" redirect, not a peek at B's row
        assert response.status_code == 302
        assert response["Location"].startswith(reverse("access:index"))

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_league_admin_edits_their_league_group(self):
        self.on()
        group = LeagueGroup.objects.create(
            league=self.w.a, season=self.w.season, name="A-Gruppe"
        )
        self.sa()
        response = self.client.post(
            reverse("access:league_table_leaguegroup_change", args=[group.pk]),
            {"league": self.w.a.pk, "season": self.w.season.pk, "name": "Neu"},
        )
        assert response.status_code == 302
        group.refresh_from_db()
        assert group.name == "Neu"

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_forged_league_change_is_refused(self):
        self.on()
        group = LeagueGroup.objects.create(
            league=self.w.a, season=self.w.season, name="A-Gruppe"
        )
        self.sa()
        response = self.client.post(
            reverse("access:league_table_leaguegroup_change", args=[group.pk]),
            {"league": self.w.b.pk, "season": self.w.season.pk, "name": "Weg"},
        )
        assert response.status_code == 200  # the form refuses B's league
        group.refresh_from_db()
        assert group.league_id == self.w.a.pk
        assert group.name == "A-Gruppe"


@override_settings(AUTHZ_CONTEXT=True)
class SharedRulesetTest(LeagueAdminBase):
    def setUp(self):
        self.on()
        self.shared = LeagueRuleset.objects.create(name="Vorgabe")
        self.own = LeagueRuleset.objects.create(name="A-Regeln", league=self.w.a)
        self.step = TieBreakStep.objects.get_or_create(
            key="win_points", defaults={"label": "Siegpunkte"}
        )[0]
        LeagueRulesetTieBreak.objects.create(
            ruleset=self.shared, step=self.step, order=1
        )
        self.sa()

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_the_shared_ruleset_is_listed_but_not_editable(self):
        response = self.client.get(
            reverse("access:league_table_leagueruleset_change", args=[self.shared.pk])
        )
        assert response.status_code == 200  # visible, read-only
        assert not response.context["has_change_permission"]

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_forged_shared_write_changes_nothing(self):
        data = ruleset_post(self.shared, name="Gekapert")
        response = self.client.post(
            reverse("access:league_table_leagueruleset_change", args=[self.shared.pk]),
            data,
        )
        assert response.status_code == 403
        self.shared.refresh_from_db()
        assert self.shared.name == "Vorgabe"

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_the_league_ruleset_is_editable(self):
        response = self.client.post(
            reverse("access:league_table_leagueruleset_change", args=[self.own.pk]),
            ruleset_post(self.own),
        )
        assert response.status_code == 302

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_the_copy_action_gives_the_league_its_own_ruleset(self):
        response = self.client.post(
            reverse("access:league_table_leagueruleset_changelist"),
            {
                "action": "copy_to_my_league",
                "_selected_action": [self.shared.pk],
            },
        )
        assert response.status_code == 302
        copy = LeagueRuleset.objects.get(league=self.w.a, name__startswith="Vorgabe (")
        assert copy.leaguerulesettiebreak_set.count() == 1
        assert self.shared.league_id is None  # the default is untouched

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_the_copy_keeps_every_scoring_field(self):
        self.shared.points_loss_same_league = 3
        self.shared.points_loss_other_league = 4
        self.shared.points_win_same_league = 2
        self.shared.save()
        self.client.post(
            reverse("access:league_table_leagueruleset_changelist"),
            {"action": "copy_to_my_league", "_selected_action": [self.shared.pk]},
        )
        copy = LeagueRuleset.objects.get(league=self.w.a, name__startswith="Vorgabe (")
        for field in LeagueRuleset._meta.concrete_fields:
            if field.name in ("id", "name", "league"):
                continue
            assert getattr(copy, field.name) == getattr(
                self.shared, field.name
            ), field.name

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_the_bulk_delete_removes_the_leagues_own_ruleset(self):
        response = self.client.post(
            reverse("access:league_table_leagueruleset_changelist"),
            {
                "action": "delete_selected",
                "_selected_action": [self.own.pk],
                "post": "yes",
            },
        )
        assert response.status_code == 302
        assert not LeagueRuleset.objects.filter(pk=self.own.pk).exists()

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_the_bulk_delete_refuses_a_shared_ruleset(self):
        response = self.client.post(
            reverse("access:league_table_leagueruleset_changelist"),
            {
                "action": "delete_selected",
                "_selected_action": [self.shared.pk],
                "post": "yes",
            },
        )
        assert response.status_code == 302  # back to the list, nothing deleted
        assert LeagueRuleset.objects.filter(pk=self.shared.pk).exists()

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_second_copy_gets_a_distinct_name(self):
        for _ in range(2):
            self.client.post(
                reverse("access:league_table_leagueruleset_changelist"),
                {"action": "copy_to_my_league", "_selected_action": [self.shared.pk]},
            )
        names = sorted(
            LeagueRuleset.objects.filter(league=self.w.a).values_list("name", flat=True)
        )
        assert names == ["A-Regeln", "Vorgabe (A)", "Vorgabe (A) 2"]

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_the_copy_is_refused_with_two_editable_leagues(self):
        Grant.objects.grant(self.la, preset="LEAGUE_ADMIN", league=self.w.b, by=SYSTEM)
        set_rollout(league=self.w.b, area="people", mode="on")
        set_rollout(league=self.w.b, area="gamedays", mode="on")
        response = self.client.post(
            reverse("access:league_table_leagueruleset_changelist"),
            {"action": "copy_to_my_league", "_selected_action": [self.shared.pk]},
        )
        assert response.status_code == 302
        assert not LeagueRuleset.objects.filter(
            league=self.w.a, name__startswith="Vorgabe ("
        ).exists()
        assert not LeagueRuleset.objects.filter(
            league=self.w.b, name__startswith="Vorgabe ("
        ).exists()

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_the_tie_break_inline_is_editable_for_the_leagues_ruleset(self):
        data = ruleset_post(
            self.own,
            **{
                "leaguerulesettiebreak_set-TOTAL_FORMS": "1",
                "leaguerulesettiebreak_set-INITIAL_FORMS": "0",
                "leaguerulesettiebreak_set-MIN_NUM_FORMS": "0",
                "leaguerulesettiebreak_set-MAX_NUM_FORMS": "1000",
                "leaguerulesettiebreak_set-0-step": self.step.pk,
                "leaguerulesettiebreak_set-0-order": "1",
                "leaguerulesettiebreak_set-0-sort_order": "descending",
            },
        )
        response = self.client.post(
            reverse("access:league_table_leagueruleset_change", args=[self.own.pk]),
            data,
        )
        assert response.status_code == 302
        assert self.own.leaguerulesettiebreak_set.count() == 1


@override_settings(AUTHZ_CONTEXT=True)
class SeasonOverrideTest(LeagueAdminBase):
    def setUp(self):
        self.on()
        self.s25 = Season.objects.create(name="2025")
        self.s27 = Season.objects.create(name="2027")
        # A's newest derived season is 2030 (the world's); use a league with a
        # clean history instead of A for the override.
        self.league = League.objects.create(name="C")
        self.on(self.league)
        self.c25 = LeagueSeasonConfig.objects.create(
            league=self.league, season=self.s25
        )
        self.c27 = LeagueSeasonConfig.objects.create(
            league=self.league, season=self.s27
        )
        Grant.objects.grant(
            self.la, preset="LEAGUE_ADMIN", league=self.league, by=SYSTEM
        )
        self.sa()

    def post(self, config, value):
        response = self.client.post(
            reverse("access:league_table_leagueseasonconfig_change", args=[config.pk]),
            {
                "league": self.league.pk,
                "season": config.season_id,
                "ruleset": "",
                "leagues_for_league_points": [],
                "group_by_leagues": "",
                "allow_officials_to_register": "",
                "officials_per_gameday_per_field": 0,
                "officials_per_gameday_number": 0,
                "check_officials_automatically": "",
                "min_officials_per_game": 0,
                "min_officials_f4_per_game": 0,
                "min_officials_f3_per_game": 0,
                "min_officials_f2_per_game": 0,
                "min_officials_f1_per_game": 0,
                "show_player_names_in_season_statistics": "",
                "top_n_players_in_season_statistics": 10,
                "show_player_names_in_gameday_statistics": "",
                "top_n_players_in_gameday_statistics": 10,
                "exclude_gamedays": [],
                "max_foreigner_marker_players": 3,
                "is_current": value,
            },
        )
        return response

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_the_override_moves_the_current_season_forward(self):
        response = self.post(self.c27, "on")
        assert response.status_code == 302
        self.c27.refresh_from_db()
        assert self.c27.current_for_league == self.league.pk
        assert current_season(self.league.pk) == self.s27

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_the_override_cannot_move_backwards(self):
        self.post(self.c27, "on")
        response = self.post(self.c25, "on")
        assert response.status_code == 200  # form error, nothing written
        self.c25.refresh_from_db()
        assert self.c25.current_for_league is None

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_season_below_the_derived_one_is_refused(self):
        SeasonLeagueTeam.objects.create(season=self.s27, league=self.league)
        response = self.post(self.c25, "on")
        assert response.status_code == 200
        self.c25.refresh_from_db()
        assert self.c25.current_for_league is None

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_second_override_row_is_refused(self):
        self.post(self.c27, "on")
        response = self.post(self.c25, "on")
        assert response.status_code == 200
        assert (
            LeagueSeasonConfig.objects.filter(current_for_league=self.league.pk).count()
            == 1
        )

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_clearing_a_forward_override_is_refused(self):
        SeasonLeagueTeam.objects.create(season=self.s25, league=self.league)
        assert self.post(self.c27, "on").status_code == 302
        response = self.post(self.c27, "")
        assert response.status_code == 200  # the D10 error, nothing written
        self.c27.refresh_from_db()
        assert self.c27.current_for_league == self.league.pk

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_deleting_a_forward_override_row_is_refused(self):
        SeasonLeagueTeam.objects.create(season=self.s25, league=self.league)
        assert self.post(self.c27, "on").status_code == 302
        response = self.client.get(
            reverse("access:league_table_leagueseasonconfig_delete", args=[self.c27.pk])
        )
        assert response.status_code == 403
        assert LeagueSeasonConfig.objects.filter(pk=self.c27.pk).exists()

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_the_override_can_be_cleared(self):
        self.post(self.c27, "on")
        response = self.post(self.c27, "")
        assert response.status_code == 302
        self.c27.refresh_from_db()
        assert self.c27.current_for_league is None


@override_settings(AUTHZ_CONTEXT=True)
class CrossLeagueGuardTest(LeagueAdminBase):
    def setUp(self):
        self.on()
        self.on(self.w.b)
        self.sa()

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_an_eligibility_rule_naming_another_league_is_refused(self):
        rule = EligibilityRule.objects.create(
            league=self.w.a,
            max_gamedays=4,
            minimum_player_strength=7,
        )
        response = self.client.post(
            reverse("access:passcheck_eligibilityrule_change", args=[rule.pk]),
            {
                "league": self.w.a.pk,
                "eligible_in": [self.w.a.pk, self.w.b.pk],
                "max_gamedays": 4,
                "max_subs_in_other_leagues": "",
                "minimum_player_strength": 7,
                "maximum_player_strength": "",
                "is_relegation_allowed": "",
                "min_gamedays_for_final": 2,
                "ignore_player_age_until": 19,
                "except_for_women": "on",
            },
        )
        # the form refuses B's league (D31); nothing is written
        assert response.status_code == 200
        rule.refresh_from_db()
        assert rule.eligible_in.count() == 0

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_an_eligibility_rule_for_the_own_league_is_saved(self):
        rule = EligibilityRule.objects.create(
            league=self.w.a,
            max_gamedays=4,
            minimum_player_strength=7,
        )
        response = self.client.post(
            reverse("access:passcheck_eligibilityrule_change", args=[rule.pk]),
            {
                "league": self.w.a.pk,
                "eligible_in": [self.w.a.pk],
                "max_gamedays": 4,
                "max_subs_in_other_leagues": "",
                "minimum_player_strength": 7,
                "maximum_player_strength": "",
                "is_relegation_allowed": "",
                "min_gamedays_for_final": 2,
                "ignore_player_age_until": 19,
                "except_for_women": "on",
            },
        )
        assert response.status_code == 302
        assert list(rule.eligible_in.values_list("pk", flat=True)) == [self.w.a.pk]

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_an_eligibility_rule_may_name_a_league_the_actor_also_admins(self):
        Grant.objects.grant(self.la, preset="LEAGUE_ADMIN", league=self.w.b, by=SYSTEM)
        rule = EligibilityRule.objects.create(
            league=self.w.a, max_gamedays=4, minimum_player_strength=7
        )
        response = self.client.post(
            reverse("access:passcheck_eligibilityrule_change", args=[rule.pk]),
            {
                "league": self.w.a.pk,
                "eligible_in": [self.w.a.pk, self.w.b.pk],
                "max_gamedays": 4,
                "max_subs_in_other_leagues": "",
                "minimum_player_strength": 7,
                "maximum_player_strength": "",
                "is_relegation_allowed": "",
                "min_gamedays_for_final": 2,
                "ignore_player_age_until": 19,
                "except_for_women": "on",
            },
        )
        assert response.status_code == 302
        assert set(rule.eligible_in.values_list("pk", flat=True)) == {
            self.w.a.pk,
            self.w.b.pk,
        }

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_team_relationship_pulling_another_leagues_team_is_refused(self):
        relationship = TeamRelationship.objects.create(team=self.w.x, league=self.w.a)
        response = self.client.post(
            reverse("access:passcheck_teamrelationship_change", args=[relationship.pk]),
            {
                "team": self.w.x.pk,
                "league": self.w.a.pk,
                "additional_teams": [self.w.z.pk],
            },
        )
        # the form refuses B's team (D31); nothing is written
        assert response.status_code == 200
        assert relationship.additional_teams.count() == 0

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_team_relationship_inside_the_league_is_saved(self):
        relationship = TeamRelationship.objects.create(team=self.w.x, league=self.w.a)
        response = self.client.post(
            reverse("access:passcheck_teamrelationship_change", args=[relationship.pk]),
            {
                "team": self.w.x.pk,
                "league": self.w.a.pk,
                "additional_teams": [self.w.y.pk],
            },
        )
        assert response.status_code == 302
        assert list(relationship.additional_teams.values_list("pk", flat=True)) == [
            self.w.y.pk
        ]


@override_settings(AUTHZ_CONTEXT=True)
class SeasonLeagueTeamRulesTest(LeagueAdminBase):
    def setUp(self):
        self.on()
        self.sa()

    def row_a(self):
        return SeasonLeagueTeam.objects.get(season=self.w.season, league=self.w.a)

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_current_season_row_cannot_be_deleted(self):
        response = self.client.get(
            reverse("access:gamedays_seasonleagueteam_delete", args=[self.row_a().pk])
        )
        assert response.status_code == 403

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_the_bulk_delete_refuses_a_current_row(self):
        response = self.client.post(
            reverse("access:gamedays_seasonleagueteam_changelist"),
            {
                "action": "delete_selected",
                "_selected_action": [self.row_a().pk],
                "post": "yes",
            },
        )
        assert response.status_code == 302  # back to the list, nothing deleted
        assert SeasonLeagueTeam.objects.filter(pk=self.row_a().pk).exists()

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_past_season_row_cannot_be_deleted(self):
        past = Season.objects.create(name="2029")
        row = SeasonLeagueTeam.objects.create(season=past, league=self.w.a)
        response = self.client.post(
            reverse("access:gamedays_seasonleagueteam_delete", args=[row.pk]),
            {"post": "yes"},
        )
        assert response.status_code == 403
        assert SeasonLeagueTeam.objects.filter(pk=row.pk).exists()

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_past_season_row_cannot_be_changed(self):
        past = Season.objects.create(name="2029")
        row = SeasonLeagueTeam.objects.create(season=past, league=self.w.a)
        response = self.client.post(
            reverse("access:gamedays_seasonleagueteam_change", args=[row.pk]),
            {
                "league": self.w.a.pk,
                "season": past.pk,
                "teams": [self.w.x.pk],
            },
        )
        assert response.status_code == 403

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_system_admin_may_delete_an_slt_row(self):
        second = User.objects.create_user("sys-two")
        Grant.objects.grant(second, preset="SYSTEM_ADMIN", by=SYSTEM)
        set_rollout(league="platform", area="admin", mode="on")
        Grant.objects.grant(
            self.system, preset="LEAGUE_ADMIN", league=self.w.a, by=SYSTEM
        )
        self.sa(self.system)
        row = self.row_a()
        response = self.client.post(
            reverse("access:gamedays_seasonleagueteam_delete", args=[row.pk]),
            {"post": "yes"},
        )
        assert response.status_code == 302
        assert not SeasonLeagueTeam.objects.filter(pk=row.pk).exists()

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_team_that_played_cannot_be_removed(self):
        row = self.row_a()
        response = self.client.post(
            reverse("access:gamedays_seasonleagueteam_change", args=[row.pk]),
            {
                "league": self.w.a.pk,
                "season": self.w.season.pk,
                "teams": [self.w.x.pk],
            },
        )
        assert response.status_code == 403  # Y played
        assert set(row.teams.values_list("pk", flat=True)) == {
            self.w.x.pk,
            self.w.y.pk,
        }

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_emptying_the_row_is_refused(self):
        row = self.row_a()
        response = self.client.post(
            reverse("access:gamedays_seasonleagueteam_change", args=[row.pk]),
            {"league": self.w.a.pk, "season": self.w.season.pk, "teams": []},
        )
        # the form itself requires at least one team; nothing is written
        assert response.status_code == 200
        assert row.teams.count() == 2

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_another_leagues_team_cannot_be_pulled_in(self):
        row = self.row_a()
        response = self.client.post(
            reverse("access:gamedays_seasonleagueteam_change", args=[row.pk]),
            {
                "league": self.w.a.pk,
                "season": self.w.season.pk,
                "teams": [self.w.x.pk, self.w.y.pk, self.w.z.pk],
            },
        )
        assert response.status_code == 403
        assert self.w.z not in row.teams.all()

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_new_team_can_join_the_current_season(self):
        row = self.row_a()
        new = Team.objects.create(name="W", description="w", location="x")
        response = self.client.post(
            reverse("access:gamedays_seasonleagueteam_change", args=[row.pk]),
            {
                "league": self.w.a.pk,
                "season": self.w.season.pk,
                "teams": [self.w.x.pk, self.w.y.pk, new.pk],
            },
        )
        assert response.status_code == 302
        assert new in row.teams.all()


@override_settings(AUTHZ_CONTEXT=True)
class TeamManagementTest(LeagueAdminBase):
    def setUp(self):
        self.on()
        self.sa()

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_league_admin_creates_a_team_in_their_league(self):
        response = self.client.post(
            reverse("access:gamedays_team_add"),
            {
                "name": "Neu",
                "description": "neu",
                "location": "Ort",
                "league": self.w.a.pk,
            },
        )
        assert response.status_code == 302
        team = Team.objects.get(name="Neu")
        row = SeasonLeagueTeam.objects.get(
            season=current_season(self.w.a), league=self.w.a
        )
        assert team in row.teams.all()

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_the_team_change_page_renders_without_the_add_only_league_field(self):
        response = self.client.get(
            reverse("access:gamedays_team_change", args=[self.w.x.pk])
        )
        assert response.status_code == 200
        assert 'name="league"' not in response.content.decode()

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_league_admin_renames_their_team(self):
        response = self.client.post(
            reverse("access:gamedays_team_change", args=[self.w.x.pk]),
            {
                "name": "X-neu",
                "description": "X",
                "location": "x",
                "league": self.w.a.pk,
            },
        )
        assert response.status_code == 302
        self.w.x.refresh_from_db()
        assert self.w.x.name == "X-neu"

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_league_admin_cannot_delete_a_team(self):
        response = self.client.get(
            reverse("access:gamedays_team_delete", args=[self.w.x.pk])
        )
        assert response.status_code == 403
        response = self.client.post(
            reverse("access:gamedays_team_changelist"),
            {
                "action": "delete_selected",
                "_selected_action": [self.w.x.pk],
                "post": "yes",
            },
        )
        assert response.status_code == 200  # no delete action offered at all
        assert Team.objects.filter(pk=self.w.x.pk).exists()

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_another_leagues_team_cannot_be_renamed(self):
        response = self.client.get(
            reverse("access:gamedays_team_change", args=[self.w.z.pk])
        )
        assert response.status_code == 302  # the admin's "object is gone" redirect
        assert response["Location"].startswith(reverse("access:index"))

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_team_cannot_be_created_in_another_league(self):
        response = self.client.post(
            reverse("access:gamedays_team_add"),
            {
                "name": "Fremd",
                "description": "fremd",
                "location": "Ort",
                "league": self.w.b.pk,
            },
        )
        # the form refuses B's league; nothing is created
        assert response.status_code == 200
        assert not Team.objects.filter(name="Fremd").exists()


@override_settings(AUTHZ_CONTEXT=True)
class PassNumberTest(LeagueAdminBase):
    def setUp(self):
        self.on()
        from gamedays.models import Person

        self.person = Person.objects.create(
            first_name="Pia",
            last_name="Spieler",
            year_of_birth=2000,
            sex=Person.FEMALE,
        )
        self.player = Player.objects.create(person=self.person, pass_number="123")
        Playerlist.objects.create(team=self.w.x, player=self.player, jersey_number=7)
        self.sa()

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_player_who_left_with_their_team_is_out(self):
        # X played in B in 2029 and now in A: the current league is A (D32)
        past = Season.objects.create(name="2029")
        old = SeasonLeagueTeam.objects.create(season=past, league=self.w.b)
        old.teams.add(self.w.x)
        self.on(self.w.b)
        self.sa(self.la_b)
        response = self.client.post(
            reverse("access:roster_player_change", args=[self.player.pk]),
            {"pass_number": "999"},
        )
        assert response.status_code == 302  # the admin's "object is gone" redirect
        assert response["Location"].startswith(reverse("access:index"))
        self.player.refresh_from_db()
        assert self.player.pass_number == "123"

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_the_league_office_corrects_the_pass_number(self):
        response = self.client.post(
            reverse("access:roster_player_change", args=[self.player.pk]),
            {"pass_number": "456"},
        )
        assert response.status_code == 302
        self.player.refresh_from_db()
        assert self.player.pass_number == "456"

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_the_league_office_sets_the_sheet_markers(self):
        response = self.client.post(
            reverse("access:roster_player_change", args=[self.player.pk]),
            {
                "pass_number": "123",
                "foreigner_marker": "on",
                "has_youth_pass": "on",
            },
        )
        assert response.status_code == 302
        self.player.refresh_from_db()
        assert self.player.foreigner_marker is True
        assert self.player.has_youth_pass is True


@override_settings(AUTHZ_CONTEXT=True)
class SingleActionGrantTest(LeagueAdminBase):
    """The site gate admits either action; each model still needs its own."""

    def setUp(self):
        self.on()
        self.tm_only = User.objects.create_user("tm-only")
        Grant.objects.grant(
            self.tm_only, action="team.manage", league=self.w.a, by=SYSTEM
        )
        self.cfg_only = User.objects.create_user("cfg-only")
        Grant.objects.grant(
            self.cfg_only, action="league.configure", league=self.w.a, by=SYSTEM
        )

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_team_manage_only_cannot_add_league_configuration(self):
        self.sa(self.tm_only)
        assert (
            self.client.get(reverse("access:league_table_leaguegroup_add")).status_code
            == 403
        )
        assert self.client.get(reverse("access:gamedays_team_add")).status_code == 200

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_league_configure_only_cannot_add_a_team(self):
        self.sa(self.cfg_only)
        assert self.client.get(reverse("access:gamedays_team_add")).status_code == 403
        assert (
            self.client.get(reverse("access:league_table_leaguegroup_add")).status_code
            == 200
        )

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_team_manage_only_cannot_change_a_pass_number(self):
        from gamedays.models import Person

        person = Person.objects.create(
            first_name="Pia", last_name="Spieler", year_of_birth=2000, sex=Person.FEMALE
        )
        self.player = Player.objects.create(person=person, pass_number="123")
        Playerlist.objects.create(team=self.w.x, player=self.player, jersey_number=7)
        self.sa(self.tm_only)
        # a read follows the site gate (the player page opens read-only) ...
        assert (
            self.client.get(
                reverse("access:roster_player_change", args=[self.player.pk])
            ).status_code
            == 200
        )
        # ... but writing the pass number needs league.configure
        response = self.client.post(
            reverse("access:roster_player_change", args=[self.player.pk]),
            {"pass_number": "999"},
        )
        assert response.status_code == 403


@override_settings(AUTHZ_CONTEXT=True)
class TeamRelationshipTeamGuardTest(LeagueAdminBase):
    def setUp(self):
        self.on()
        self.relationship = TeamRelationship.objects.create(
            team=self.w.x, league=self.w.a
        )
        self.sa()

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_foreign_primary_team_cannot_be_chosen(self):
        response = self.client.post(
            reverse(
                "access:passcheck_teamrelationship_change", args=[self.relationship.pk]
            ),
            {
                "team": self.w.z.pk,
                "league": self.w.a.pk,
                "additional_teams": [],
            },
        )
        assert response.status_code == 200  # the form refuses B's team
        self.relationship.refresh_from_db()
        assert self.relationship.team_id == self.w.x.pk

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_its_own_team_is_accepted(self):
        response = self.client.post(
            reverse(
                "access:passcheck_teamrelationship_change", args=[self.relationship.pk]
            ),
            {
                "team": self.w.y.pk,
                "league": self.w.a.pk,
                "additional_teams": [self.w.x.pk],
            },
        )
        assert response.status_code == 302
        self.relationship.refresh_from_db()
        assert self.relationship.team_id == self.w.y.pk

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_direct_partner_may_be_marked_as_a_lower_team(self):
        response = self.client.post(
            reverse(
                "access:passcheck_teamrelationship_change", args=[self.relationship.pk]
            ),
            {
                "team": self.w.x.pk,
                "league": self.w.a.pk,
                "additional_teams": [self.w.y.pk],
                "lower_teams": [self.w.y.pk],
            },
        )
        assert response.status_code == 302
        assert list(self.relationship.lower_teams.values_list("pk", flat=True)) == [
            self.w.y.pk
        ]

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_lower_team_that_is_not_a_direct_partner_is_refused(self):
        response = self.client.post(
            reverse(
                "access:passcheck_teamrelationship_change", args=[self.relationship.pk]
            ),
            {
                "team": self.w.x.pk,
                "league": self.w.a.pk,
                "additional_teams": [self.w.x.pk],
                "lower_teams": [self.w.y.pk],
            },
        )
        assert response.status_code == 403, response.context["adminform"].form.errors
        assert self.relationship.lower_teams.count() == 0

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_partner_playing_in_another_league_too_is_refused(self):
        extra = SeasonLeagueTeam.objects.get(season=self.w.season, league=self.w.b)
        extra.teams.add(self.w.x)
        response = self.client.post(
            reverse(
                "access:passcheck_teamrelationship_change", args=[self.relationship.pk]
            ),
            {
                "team": self.w.x.pk,
                "league": self.w.a.pk,
                "additional_teams": [self.w.x.pk],
                "lower_teams": [],
            },
        )
        assert response.status_code == 403
        assert self.relationship.additional_teams.count() == 0

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_guard_refuses_a_relationship_whose_team_is_outside_the_editable_leagues(
        self,
    ):
        from types import SimpleNamespace

        from django.core.exceptions import PermissionDenied
        from django.test import RequestFactory

        from access.league_admin import league_admin_site

        relationship = TeamRelationship.objects.create(team=self.w.z, league=self.w.a)
        request = RequestFactory().get("/")
        request.user = self.la
        admin = league_admin_site._registry[TeamRelationship]
        form = SimpleNamespace(cleaned_data={"additional_teams": [], "lower_teams": []})
        with self.assertRaises(PermissionDenied):
            admin.guard(request, relationship, form, change=True)


@override_settings(AUTHZ_CONTEXT=True)
class TeamRelationshipClubGuardTest(LeagueAdminBase):
    """Club membership is the Verein source of truth (#3240)."""

    def setUp(self):
        self.on()
        self.relationship = TeamRelationship.objects.create(
            team=self.w.x, league=self.w.a
        )

    def _guard(self, partner):
        from types import SimpleNamespace

        from django.test import RequestFactory

        from access.league_admin import league_admin_site

        relationship = TeamRelationship.objects.select_related("team").get(
            pk=self.relationship.pk
        )
        request = RequestFactory().get("/")
        request.user = self.la
        admin = league_admin_site._registry[TeamRelationship]
        form = SimpleNamespace(
            cleaned_data={"additional_teams": [partner], "lower_teams": []}
        )
        return admin.guard(request, relationship, form, change=True)

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_partner_outside_the_club_is_refused(self):
        from django.core.exceptions import PermissionDenied

        from gamedays.models import Club, Team

        club = Club.objects.create(name="Guard Club A")
        Team.objects.filter(pk=self.w.x.pk).update(club=club)

        with self.assertRaises(PermissionDenied):
            self._guard(self.w.y)

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_partner_in_the_same_club_is_accepted(self):
        from gamedays.models import Club, Team

        club = Club.objects.create(name="Guard Club B")
        Team.objects.filter(pk__in=[self.w.x.pk, self.w.y.pk]).update(club=club)

        assert self._guard(self.w.y) is None

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_unassigned_teams_skip_the_club_check(self):
        assert self._guard(self.w.y) is None


@override_settings(AUTHZ_CONTEXT=True)
class RemainingRegistrationsTest(LeagueAdminBase):
    def setUp(self):
        self.on()
        self.config = LeagueSeasonConfig.objects.create(
            league=self.w.a, season=self.w.season
        )
        self.step = TieBreakStep.objects.get_or_create(
            key="win_points", defaults={"label": "Siegpunkte"}
        )[0]
        self.sa()

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_the_override_add_page_renders_for_the_league(self):
        assert (
            self.client.get(
                reverse("access:league_table_overrideofficialgamedaysetting_add")
            ).status_code
            == 200
        )

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_an_override_for_the_configs_gameday_is_saved(self):
        response = self.client.post(
            reverse("access:league_table_overrideofficialgamedaysetting_add"),
            {
                "league_season_config": self.config.pk,
                "gameday": self.w.gd.pk,
                "allow_officials_to_register": "on",
                "officials_per_gameday_per_field": 2,
                "officials_per_gameday_number": 0,
            },
        )
        assert response.status_code == 302
        row = OverrideOfficialGamedaySetting.objects.get()
        assert row.gameday_id == self.w.gd.pk

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_an_override_for_another_leagues_gameday_is_refused(self):
        response = self.client.post(
            reverse("access:league_table_overrideofficialgamedaysetting_add"),
            {
                "league_season_config": self.config.pk,
                "gameday": self.w.gd_b.pk,
                "allow_officials_to_register": "on",
                "officials_per_gameday_per_field": 2,
                "officials_per_gameday_number": 0,
            },
        )
        assert response.status_code == 403
        assert not OverrideOfficialGamedaySetting.objects.exists()

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_point_adjustment_for_the_leagues_team_is_saved(self):
        response = self.client.post(
            reverse("access:league_table_teampointadjustments_add"),
            {
                "league_season_config": self.config.pk,
                "team": self.w.x.pk,
                "sum_points": "1.5",
                "tie_step_for_sum_points": self.step.pk,
            },
        )
        assert response.status_code == 302
        assert TeamPointAdjustments.objects.get().team_id == self.w.x.pk

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_point_adjustment_for_another_leagues_team_is_refused(self):
        response = self.client.post(
            reverse("access:league_table_teampointadjustments_add"),
            {
                "league_season_config": self.config.pk,
                "team": self.w.z.pk,
                "sum_points": "1.5",
                "tie_step_for_sum_points": self.step.pk,
            },
        )
        assert response.status_code == 403
        assert not TeamPointAdjustments.objects.exists()


@override_settings(AUTHZ_CONTEXT=True)
class SystemAdminSiteTest(LeagueAdminBase):
    """D5/D14: a system admin's cross-league surface is /admin/; the tenant
    site opens only for the leagues it also administers, and D31 lets it name
    any league as a reference."""

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_pure_system_admin_stays_out(self):
        self.on()
        self.sa(self.system)
        response = self.client.get(reverse("access:league-admin"))
        assert response.status_code == 302

    # query-assertion-exempt: rule outcome; the page and write costs are measured in QueryBudgetTest
    def test_a_system_admin_who_administers_a_league_can_name_any_league(self):
        self.on()
        self.on(self.w.b)
        Grant.objects.grant(
            self.system, preset="LEAGUE_ADMIN", league=self.w.a, by=SYSTEM
        )
        self.sa(self.system)
        assert self.client.get(reverse("access:league-admin")).status_code == 200
        rule = EligibilityRule.objects.create(
            league=self.w.a, max_gamedays=4, minimum_player_strength=7
        )
        response = self.client.post(
            reverse("access:passcheck_eligibilityrule_change", args=[rule.pk]),
            {
                "league": self.w.a.pk,
                "eligible_in": [self.w.a.pk, self.w.b.pk],
                "max_gamedays": 4,
                "max_subs_in_other_leagues": "",
                "minimum_player_strength": 7,
                "maximum_player_strength": "",
                "is_relegation_allowed": "",
                "min_gamedays_for_final": 2,
                "ignore_player_age_until": 19,
                "except_for_women": "on",
            },
        )
        assert response.status_code == 302
        assert set(rule.eligible_in.values_list("pk", flat=True)) == {
            self.w.a.pk,
            self.w.b.pk,
        }
        # B's rows stay out of the tenant site: only A is administered there
        foreign = LeagueGroup.objects.create(
            league=self.w.b, season=self.w.season, name="B-Gruppe"
        )
        assert (
            self.client.get(
                reverse("access:league_table_leaguegroup_change", args=[foreign.pk])
            ).status_code
            == 302
        )


@override_settings(AUTHZ_CONTEXT=True)
class HelperTest(LeagueAdminBase):
    # query-assertion-exempt: a direct helper call, no page
    def test_no_league_is_never_editable(self):
        from django.test import RequestFactory

        from access.league_admin import may_action

        request = RequestFactory().get("/")
        request.user = self.la
        assert may_action(request, "league.configure", None) is False


@override_settings(AUTHZ_CONTEXT=True)
class QueryBudgetTest(LeagueAdminBase):
    """The site gate and the tenant pages cost a bounded number of queries.

    Each test warms Django's process-wide caches (content types, auth
    permissions) with one unmeasured request first, so the number below is the
    request's own cost and does not depend on test order.
    """

    def setUp(self):
        self.on()
        self.group = LeagueGroup.objects.create(
            league=self.w.a, season=self.w.season, name="A-Gruppe"
        )
        self.sa()

    def test_the_site_index_does_not_grow_with_the_leagues(self):
        self.client.get(reverse("access:league-admin"))  # warm
        with self.assertNumQueries(6):
            response = self.client.get(reverse("access:league-admin"))
        assert response.status_code == 200
        body = response.content.decode()
        # UI review #3146 (MEDIUM 11): the site index is German, with no raw
        # app label and no "adjustmentss" typo.
        assert "Liga-Tabelle" in body
        assert "Team-Punktkorrekturen" in body
        assert "League_Table" not in body
        assert "Team point adjustmentss" not in body
        for english in (
            "Season league teams",
            "Eligibility rules",
            "Team relationships",
            ">Players<",
        ):
            assert english not in body, english
        for german in (
            "Saison-Liga-Teams",
            "Spielberechtigungen",
            "Team-Beziehungen",
            ">Spieler<",
        ):
            assert german in body, german
        assert ">Spieltage<" in body
        assert ">Passkontrolle<" in body
        assert ">Kader<" in body
        LeagueGroup.objects.create(
            league=self.w.b, season=self.w.season, name="B-Gruppe"
        )
        with self.assertNumQueries(6):
            response = self.client.get(reverse("access:league-admin"))
        assert response.status_code == 200

    def test_the_changelist_does_not_grow_with_the_rows(self):
        self.client.get(reverse("access:league_table_leaguegroup_changelist"))  # warm
        with self.assertNumQueries(9):
            response = self.client.get(
                reverse("access:league_table_leaguegroup_changelist")
            )
        assert response.status_code == 200
        LeagueGroup.objects.bulk_create(
            [
                LeagueGroup(league=self.w.a, season=self.w.season, name=f"G{n}")
                for n in range(5)
            ]
        )
        with self.assertNumQueries(9):
            response = self.client.get(
                reverse("access:league_table_leaguegroup_changelist")
            )
        assert response.status_code == 200

    def test_the_change_page_does_not_grow_with_the_leagues(self):
        url = reverse("access:league_table_leaguegroup_change", args=[self.group.pk])
        self.client.get(url)  # warm
        with self.assertNumQueries(9):
            response = self.client.get(url)
        assert response.status_code == 200

    def test_a_write_costs_the_guards_and_the_save(self):
        url = reverse("access:league_table_leaguegroup_change", args=[self.group.pk])
        self.client.get(url)  # warm
        with self.assertNumQueries(13):
            response = self.client.post(
                url,
                {
                    "league": self.w.a.pk,
                    "season": self.w.season.pk,
                    "name": "Neu",
                },
            )
        assert response.status_code == 302
