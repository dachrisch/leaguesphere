"""Branch-level tests for the tenant admin plumbing (R4-3).

These call the admin methods directly so every permission/guard shape (an
object and none, own and foreign, write allowed and refused) is exercised; the
page-level behaviour and the tenant isolation are in ``test_league_admin.py``.
"""

from types import SimpleNamespace

from django.contrib.auth.models import User
from django.contrib.messages.storage.fallback import FallbackStorage
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import RequestFactory, TestCase, override_settings

from access.league_admin import (
    LeagueAdminAuthenticationForm,
    league_admin_site,
    may_action,
    site_visible,
)
from access.models import SYSTEM, Grant
from access.service.rollout import set_rollout
from access.tests.world import World
from gamedays.models import League, Person, Season, SeasonLeagueTeam, Team
from league_table.models import (
    LeagueGroup,
    LeagueRuleset,
    LeagueSeasonConfig,
    TeamPointAdjustments,
    TieBreakStep,
    OverrideOfficialGamedaySetting,
)
from passcheck.models import EligibilityRule, TeamRelationship
from roster.models import Player, Playerlist


def _request(user, path="/league-admin/"):
    request = RequestFactory().get(path)
    request.user = user
    request.session = {}
    request._messages = FallbackStorage(request)
    return request


def _form(**cleaned):
    return SimpleNamespace(cleaned_data=cleaned)


@override_settings(AUTHZ_CONTEXT=True)
class BranchBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.la = User.objects.create_user("la")
        Grant.objects.grant(cls.la, preset="LEAGUE_ADMIN", league=cls.w.a, by=SYSTEM)
        cls.outsider = User.objects.create_user("out")

    def setUp(self):
        self.on(self.w.a)

    def on(self, league):
        for area in ("people", "gamedays"):
            set_rollout(league=league, area=area, mode="on")

    def admin(self, model):
        return league_admin_site._registry[model]


class SiteHelpersTest(BranchBase):
    # query-assertion-exempt: direct helper calls, no pages
    def test_site_visible_without_a_request_user(self):
        assert site_visible(SimpleNamespace()) is False

    # query-assertion-exempt: direct helper calls, no pages
    def test_site_visible_refuses_an_anonymous_user(self):
        from django.contrib.auth.models import AnonymousUser

        assert site_visible(_request(AnonymousUser())) is False

    @override_settings(AUTHZ_CONTEXT=False)
    # query-assertion-exempt: direct helper calls, no pages
    def test_site_visible_with_authz_context_off(self):
        assert site_visible(_request(self.la)) is False

    # query-assertion-exempt: direct helper calls, no pages
    def test_site_visible_refuses_an_inactive_user(self):
        inactive = User.objects.create_user("inactive", is_active=False)
        request = _request(inactive)
        request.user = inactive
        assert site_visible(request) is False

    # query-assertion-exempt: direct helper calls, no pages
    def test_site_leagues_caches_its_answer_on_the_actor(self):
        from access.league_admin import site_leagues
        from core.authz.views import actor_for

        actor, _ = actor_for(_request(self.la))
        first = site_leagues(actor)
        assert first == {self.w.a.pk}
        assert site_leagues(actor) == first  # the cached branch

    # query-assertion-exempt: direct helper calls, no pages
    def test_an_outsider_gets_no_site_leagues(self):
        from access.league_admin import site_leagues
        from core.authz.views import actor_for

        actor, _ = actor_for(_request(self.outsider))
        assert site_leagues(actor) == frozenset()

    # query-assertion-exempt: direct helper calls, no pages
    def test_may_action_without_a_league_is_false(self):
        assert may_action(_request(self.la), "league.configure", None) is False

    # query-assertion-exempt: the login form's confirm method, no page
    def test_the_login_form_needs_an_active_user(self):
        form = LeagueAdminAuthenticationForm()
        form.username_field = SimpleNamespace(verbose_name="Benutzername")
        form.error_messages = {"invalid_login": "invalid"}
        inactive = User.objects.create_user("off", is_active=False)
        with self.assertRaises(ValidationError):
            form.confirm_login_allowed(inactive)
        active = User.objects.create_user("on")
        assert form.confirm_login_allowed(active) is None


class GenericAdminTest(BranchBase):
    def setUp(self):
        super().setUp()
        self.group = LeagueGroup.objects.create(
            league=self.w.a, season=self.w.season, name="A-Gruppe"
        )

    # query-assertion-exempt: direct admin method calls, no pages
    def test_permissions_and_querysets_cover_object_and_none(self):
        admin = self.admin(LeagueGroup)
        request = _request(self.la)
        assert admin.has_view_permission(request) is True
        assert admin.has_view_permission(request, self.group) is True
        assert admin.has_change_permission(request) is True
        assert admin.has_change_permission(request, self.group) is True
        assert admin.has_delete_permission(request) is True
        assert admin.get_queryset(request).count() == 1
        # an outsider: no site leagues, the queryset is empty (the other branch)
        out = self.admin(LeagueGroup)
        out_request = _request(self.outsider)
        assert out.has_view_permission(out_request) is False
        assert out.get_queryset(out_request).count() == 0

    # query-assertion-exempt: direct admin method calls, no pages
    def test_the_module_and_add_permissions_follow_the_gate(self):
        admin = self.admin(LeagueGroup)
        assert admin.has_add_permission(_request(self.la)) is True
        assert admin.has_add_permission(_request(self.outsider)) is False
        assert admin.has_module_permission(_request(self.la)) is True
        assert admin.has_module_permission(_request(self.outsider)) is False

    # query-assertion-exempt: direct admin method calls, no pages
    def test_the_guard_refuses_a_foreign_row(self):
        admin = self.admin(LeagueGroup)
        foreign = LeagueGroup(league=self.w.b, season=self.w.season, name="B")
        with self.assertRaises(PermissionDenied):
            admin.guard(_request(self.la), foreign, _form(), False)

    # query-assertion-exempt: direct admin method calls, no pages
    def test_the_foreignkey_hook_leaves_other_fields_alone(self):
        admin = self.admin(LeagueGroup)
        field = LeagueGroup._meta.get_field("season")
        result = admin.formfield_for_foreignkey(field, _request(self.la))
        assert result is not None

    # query-assertion-exempt: direct admin method calls, no pages
    def test_the_bulk_delete_action_is_absent_without_the_right(self):
        actions = self.admin(LeagueGroup).get_actions(_request(self.outsider))
        assert "delete_selected" not in actions


class RulesetAdminTest(BranchBase):
    def setUp(self):
        super().setUp()
        self.shared = LeagueRuleset.objects.create(name="Vorgabe")
        self.own = LeagueRuleset.objects.create(name="A-Regeln", league=self.w.a)

    # query-assertion-exempt: direct admin method calls, no pages
    def test_shared_and_own_ruleset_permission_shapes(self):
        admin = self.admin(LeagueRuleset)
        request = _request(self.la)
        assert admin.has_view_permission(request) is True
        assert admin.has_view_permission(request, self.shared) is True
        assert admin.has_view_permission(request, self.own) is True
        assert admin.has_change_permission(request) is True
        assert admin.has_change_permission(request, self.shared) is False
        assert admin.has_change_permission(request, self.own) is True
        assert admin.has_delete_permission(request, self.shared) is False
        assert admin.has_delete_permission(request, self.own) is True

    # query-assertion-exempt: direct admin method calls, no pages
    def test_the_copy_ignores_a_non_shared_selection(self):
        admin = self.admin(LeagueRuleset)
        request = _request(self.la)
        admin.copy_to_my_league(request, LeagueRuleset.objects.filter(pk=self.own.pk))
        assert not LeagueRuleset.objects.filter(
            league=self.w.a, name__startswith="A-Regeln ("
        ).exists()


class ConfigAdminGuardTest(BranchBase):
    def setUp(self):
        super().setUp()
        self.config = LeagueSeasonConfig.objects.create(
            league=self.w.a, season=self.w.season
        )

    # query-assertion-exempt: direct admin method calls, no pages
    def test_the_gameday_hook_leaves_other_fields_alone(self):
        admin = self.admin(LeagueSeasonConfig)
        field = LeagueSeasonConfig._meta.get_field("season")
        assert admin.formfield_for_foreignkey(field, _request(self.la)) is not None

    # query-assertion-exempt: direct admin method calls, no pages
    def test_a_foreign_excluded_gameday_is_refused_and_an_own_one_passes(self):
        admin = self.admin(LeagueSeasonConfig)
        request = _request(self.la)
        with self.assertRaises(PermissionDenied):
            admin.guard(
                request,
                self.config,
                _form(exclude_gamedays=[self.w.gd_b]),
                True,
            )
        admin.guard(request, self.config, _form(), True)
        admin.guard(request, self.config, _form(exclude_gamedays=[self.w.gd]), True)


class OverrideAndAdjustmentGuardTest(BranchBase):
    def setUp(self):
        super().setUp()
        self.config = LeagueSeasonConfig.objects.create(
            league=self.w.a, season=self.w.season
        )

    # query-assertion-exempt: direct admin method calls, no pages
    def test_the_hooks_leave_other_fields_alone(self):
        request = _request(self.la)
        override = self.admin(OverrideOfficialGamedaySetting)
        adjustment = self.admin(TeamPointAdjustments)
        assert (
            override.formfield_for_foreignkey(
                OverrideOfficialGamedaySetting._meta.get_field("gameday"), request
            )
            is not None
        )
        assert (
            adjustment.formfield_for_foreignkey(
                TeamPointAdjustments._meta.get_field("team"), request
            )
            is not None
        )

    # query-assertion-exempt: direct admin method calls, no pages
    def test_an_adjustment_for_a_team_outside_the_config_is_refused(self):
        admin = self.admin(TeamPointAdjustments)
        request = _request(self.la)
        row = TeamPointAdjustments(
            league_season_config=self.config,
            team=self.w.x,
            sum_points=1,
            tie_step_for_sum_points=TieBreakStep.objects.get_or_create(
                key="win_points", defaults={"label": "Siegpunkte"}
            )[0],
        )
        admin.guard(request, row, _form(), False)
        row.team = self.w.z
        with self.assertRaises(PermissionDenied):
            admin.guard(request, row, _form(), False)


class SeasonLeagueTeamGuardTest(BranchBase):
    def setUp(self):
        super().setUp()
        self.row = SeasonLeagueTeam.objects.get(season=self.w.season, league=self.w.a)

    # query-assertion-exempt: direct admin method calls, no pages
    def test_a_new_league_without_a_season_passes_the_derived_check(self):
        league = League.objects.create(name="Fresh")
        self.on(league)
        Grant.objects.grant(self.la, preset="LEAGUE_ADMIN", league=league, by=SYSTEM)
        admin = self.admin(SeasonLeagueTeam)
        unsaved = SeasonLeagueTeam(season=self.w.season, league=league)
        admin.guard(_request(self.la), unsaved, _form(teams=[]), False)

    # query-assertion-exempt: direct admin method calls, no pages
    def test_emptying_the_row_is_refused_at_the_guard(self):
        admin = self.admin(SeasonLeagueTeam)
        with self.assertRaises(PermissionDenied):
            admin.guard(_request(self.la), self.row, _form(teams=[]), True)

    # query-assertion-exempt: direct admin method calls, no pages
    def test_removing_an_unplayed_team_passes(self):
        extra = Team.objects.create(name="W", description="w", location="x")
        self.row.teams.add(extra)
        admin = self.admin(SeasonLeagueTeam)
        admin.guard(
            _request(self.la),
            self.row,
            _form(teams=[self.w.x, self.w.y]),
            True,
        )


class TeamAdminBranchesTest(BranchBase):
    # query-assertion-exempt: direct admin/form calls, no pages
    def test_the_form_without_a_league_needs_one(self):
        from access.league_admin import TeamAdminForm

        form = TeamAdminForm(
            data={"name": "Neu", "description": "neu", "location": "Ort"}
        )
        form.fields["league"].queryset = League.objects.all()
        assert form.is_valid() is False

    # query-assertion-exempt: direct admin/form calls, no pages
    def test_the_form_refuses_a_league_without_a_season(self):
        from access.league_admin import TeamAdminForm

        league = League.objects.create(name="Fresh")
        form = TeamAdminForm(
            data={
                "name": "Neu",
                "description": "neu",
                "location": "Ort",
                "league": league.pk,
            }
        )
        form.fields["league"].queryset = League.objects.all()
        assert form.is_valid() is False
        assert "keine Saison" in str(form.errors)

    # query-assertion-exempt: direct admin method calls, no pages
    def test_the_guard_shapes(self):
        admin = self.admin(Team)
        request = _request(self.la)
        with self.assertRaises(PermissionDenied):
            admin.guard(request, self.w.x, _form(league=self.w.b), False)
        with self.assertRaises(PermissionDenied):
            admin.guard(request, self.w.x, _form(league=None), False)
        with self.assertRaises(PermissionDenied):
            admin.guard(request, self.w.z, _form(), True)  # B's team, not editable
        admin.guard(request, self.w.x, _form(), True)

    # query-assertion-exempt: direct admin method calls, no pages
    def test_team_view_and_queryset_shapes(self):
        admin = self.admin(Team)
        request = _request(self.la)
        assert admin.has_view_permission(request) is True
        assert admin.has_view_permission(request, self.w.x) is True
        assert admin.has_view_permission(request, self.w.z) is False
        assert admin.get_queryset(request).count() == 2
        assert admin.get_queryset(_request(self.outsider)).count() == 0


class EligibilityAndRelationshipGuardTest(BranchBase):
    def setUp(self):
        super().setUp()
        self.rule = EligibilityRule.objects.create(
            league=self.w.a, max_gamedays=4, minimum_player_strength=7
        )
        self.relationship = TeamRelationship.objects.create(
            team=self.w.x, league=self.w.a
        )

    # query-assertion-exempt: direct admin method calls, no pages
    def test_the_rule_guard_without_a_named_league_and_with_a_foreign_one(self):
        admin = self.admin(EligibilityRule)
        request = _request(self.la)
        admin.guard(request, self.rule, _form(), True)
        with self.assertRaises(PermissionDenied):
            admin.guard(request, self.rule, _form(eligible_in=[self.w.b]), True)
        # the many-to-many hook narrows its field
        field = EligibilityRule._meta.get_field("eligible_in")
        assert admin.formfield_for_manytomany(field, request) is not None

    # query-assertion-exempt: direct admin method calls, no pages
    def test_the_relationship_guards(self):
        admin = self.admin(TeamRelationship)
        request = _request(self.la)
        # a foreign primary team is refused directly, even past the form
        foreign = TeamRelationship(team=self.w.z, league=self.w.a)
        with self.assertRaises(PermissionDenied):
            admin.guard(request, foreign, _form(additional_teams=[]), True)
        admin.guard(
            request,
            self.relationship,
            _form(additional_teams=[self.w.y]),
            True,
        )
        with self.assertRaises(PermissionDenied):
            admin.guard(
                request,
                self.relationship,
                _form(additional_teams=[self.w.z]),
                True,
            )
        # the hooks narrow their fields; the FK hook leaves another FK alone
        assert (
            admin.formfield_for_foreignkey(
                TeamRelationship._meta.get_field("league"), request
            )
            is not None
        )
        assert (
            admin.formfield_for_manytomany(
                TeamRelationship._meta.get_field("additional_teams"), request
            )
            is not None
        )


class PlayerAdminTest(BranchBase):
    def setUp(self):
        super().setUp()
        person = Person.objects.create(
            first_name="Pia", last_name="Spieler", year_of_birth=2000, sex=Person.FEMALE
        )
        self.player = Player.objects.create(person=person, pass_number="1")
        Playerlist.objects.create(team=self.w.x, player=self.player, jersey_number=7)
        self.foreign_person = Person.objects.create(
            first_name="Ben", last_name="Fremd", year_of_birth=2000, sex=Person.MALE
        )
        self.foreign = Player.objects.create(
            person=self.foreign_person, pass_number="2"
        )
        Playerlist.objects.create(team=self.w.z, player=self.foreign, jersey_number=8)

    # query-assertion-exempt: direct admin method calls, no pages
    def test_permission_shapes_and_the_guard(self):
        admin = self.admin(Player)
        request = _request(self.la)
        assert admin.has_view_permission(request) is True
        assert admin.has_view_permission(request, self.player) is True
        assert admin.has_view_permission(request, self.foreign) is False
        assert admin.has_change_permission(request) is True
        assert admin.has_change_permission(request, self.player) is True
        assert admin.has_change_permission(request, self.foreign) is False
        admin.guard(request, self.player, _form(), True)
        with self.assertRaises(PermissionDenied):
            admin.guard(request, self.foreign, _form(), True)

    # query-assertion-exempt: direct admin method calls, no pages
    def test_no_change_without_the_area(self):
        set_rollout(league=self.w.a, area="gamedays", mode="off")
        admin = self.admin(Player)
        request = _request(self.la)
        assert admin.has_change_permission(request) is False


class TeamRelationFormHooksTest(BranchBase):
    # query-assertion-exempt: direct admin method calls, no pages
    def test_the_relationship_hooks_narrow_and_leave_other_fields_alone(self):
        admin = self.admin(TeamRelationship)
        request = _request(self.la)
        assert (
            admin.formfield_for_foreignkey(
                TeamRelationship._meta.get_field("team"), request
            )
            is not None
        )
        assert (
            admin.formfield_for_manytomany(
                TeamRelationship._meta.get_field("additional_teams"), request
            )
            is not None
        )
