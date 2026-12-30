"""``/league-admin/``: the league configuration surface (R4-3, D14, D22).

A second ``AdminSite`` next to ``/admin/``. Its registrations are explicit and
tenant-filtered: a league admin (``LEAGUE_ADMIN`` or a league-scoped
``team.manage``/``league.configure`` grant, D40/D14) sees and edits only rows of
their own league(s), without needing ``is_staff``. ``/admin/`` stays the system
admin's surface.

Two gates, deliberately different (D33, D57):

* the site itself follows the ``people`` area: a league opens
  ``/league-admin/`` when its ``people`` area is *on* and the actor holds the
  site grant there. The menu entry is gated by the same condition.
* each model write follows its own catalogue action's area
  (``access.actions.ACTION_AREA``): ``league.configure`` and ``team.manage``
  live in ``gamedays``. A league whose ``people`` area is *on* but whose
  ``gamedays`` area is *off* opens the site read-only and refuses every edit.

Every decision goes through ``decide()`` with ``legacy=False``: the surface is
new, so there is no older rule to keep while its area is off. Nothing here
changes an existing page.
"""

from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.contrib.admin import AdminSite, TabularInline
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.admin.options import ActionLocation
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.utils.translation import ngettext
from django.db.models import Count, Q
from django.urls import path

from access import actions as catalogue
from access.policy import grants_for
from access.service.rollout import modes_for
from core.authz import OFF, ON, decide
from core.authz.errors import REFUSED_DETAIL
from core.authz.views import actor_for
from gamedays.models import Club, Gameinfo, League, SeasonLeagueTeam, Team
from gamedays.service.season import (
    current_league_ids,
    current_season,
    teams_currently_in,
    teams_for,
)
from gamedays.service.sg_service import SGError, set_sg_clubs, validate_sg_clubs
from league_table.forms import (
    LeagueSeasonConfigForm,
    OverrideOfficialGamedaySettingForm,
    derived_current_season,
)
from league_table.models import (
    LeagueGroup,
    LeagueRuleset,
    LeagueRulesetTieBreak,
    LeagueSeasonConfig,
    OverrideOfficialGamedaySetting,
    TeamPointAdjustments,
)
from passcheck.models import (
    EligibilityRule,
    TeamRelationship,
    partners_outside_club,
)
from roster.models import Player, Playerlist

# The site gate (D57): the plan's area table puts ``/league-admin/`` in `people`.
SITE_AREA = "people"
# A grant that opens the site at all: the league admin preset holds both; a
# single-action grant of either also counts.
SITE_ACTIONS = frozenset({"league.configure", "team.manage"})
CONFIG_ACTION = "league.configure"
TEAM_ACTION = "team.manage"


def site_leagues(actor) -> frozenset:
    """League ids where the actor may open ``/league-admin/`` (cached per request).

    ``people`` *on* there and a league-scoped site grant. One rollout query and
    one grants query per request, whatever the number of leagues.
    """
    cached = actor.cache.get("league_admin_leagues")
    if cached is not None:
        return cached
    league_ids = frozenset()
    people_on = {
        int(scope.split(":", 1)[1])
        for (scope, area), mode in modes_for(actor).items()
        if area == SITE_AREA and mode == ON and scope.startswith("league:")
    }
    if people_on:
        league_ids = frozenset(
            held.league_id
            for held in grants_for(actor)
            if held.league_id in people_on and not SITE_ACTIONS.isdisjoint(held.actions)
        )
    actor.cache["league_admin_leagues"] = league_ids
    return league_ids


def site_visible(request) -> bool:
    """Does this request open ``/league-admin/`` at all?"""
    user = getattr(request, "user", None)
    if not getattr(settings, "AUTHZ_CONTEXT", False) or user is None:
        return False
    if not user.is_authenticated or not user.is_active:
        return False
    actor, _unused = actor_for(request)
    return bool(site_leagues(actor))


def may_action(request, action: str, league_id) -> bool:
    """``action`` on one league, through its area's switch (``legacy=False``)."""
    if league_id is None:
        return False
    actor, _unused = actor_for(request)
    # a stub, not a fetch: league_ids_of only reads the pk
    return decide(actor, action, League(pk=league_id), legacy=lambda: False)


class LeagueAdminAuthenticationForm(AdminAuthenticationForm):
    """The league admins' login form: no ``is_staff`` requirement (D14).

    Django's admin form refuses a non-staff account before ``has_permission``
    runs; that would keep every league admin without ``is_staff`` out of the
    surface. The site's own gate decides instead.
    """

    def confirm_login_allowed(self, user):
        if not user.is_active:
            raise ValidationError(
                self.error_messages["invalid_login"],
                params={"username": self.username_field.verbose_name},
            )


class LeagueAdminSite(AdminSite):
    """The league admins' admin site. Mounted at ``/league-admin/``.

    ``name`` is the instance namespace, so ``reverse("access:league-admin")``
    and every ``access:<app>_<model>_changelist`` resolve. Django's own admin
    templates reverse ``admin:index`` with ``current_app`` set to this name, so
    they keep pointing at this site's pages.
    """

    name = "access"
    site_header = "Liga-Verwaltung"
    site_title = "Liga-Verwaltung"
    index_title = "Liga-Verwaltung"
    login_form = LeagueAdminAuthenticationForm

    def has_permission(self, request):
        return site_visible(request)

    def get_urls(self):
        urls = super().get_urls()
        # A stable reverse name for other code (R6-3): `access:league-admin`.
        return [path("", self.admin_view(self.index), name="league-admin")] + urls


# AdminSite.__init__ takes the instance namespace; passing it explicitly keeps
# this site's namespace distinct from the default site's "admin" (W005).
league_admin_site = LeagueAdminSite(name="access")


def _delete_selected_checked(modeladmin, request, queryset):
    """Django's bulk delete, after every selected row passed its own check."""
    from django.contrib.admin.actions import delete_selected

    for obj in queryset:
        if not modeladmin.has_delete_permission(request, obj):
            modeladmin.message_user(
                request,
                _("access.admin.delete_blocked"),
                messages.ERROR,
            )
            return None
    return delete_selected(modeladmin, request, queryset)


class TenantModelAdmin(admin.ModelAdmin):
    """A model admin whose rows, views and writes are scoped to a league.

    Subclasses say how a row reaches its league (``object_league_ids`` /
    ``tenant_queryset``) and which catalogue action guards its edits. Reads use
    the site gate; writes use ``decide()`` on the row's league and the action's
    own area, with ``legacy=False`` (this surface did not exist before).
    """

    tenant_action = CONFIG_ACTION

    # --- the request's actor and leagues -------------------------------
    def _actor(self, request):
        return actor_for(request)[0]

    def site_leagues(self, request) -> frozenset:
        return site_leagues(self._actor(request))

    def editable_leagues(self, request) -> frozenset:
        """Site leagues where the actor holds this admin's action, area *on*.

        The site gate admits a league admin through either site action; this
        also requires *this* model's action, so a ``team.manage``-only grant
        cannot add league configuration, and ``league.configure`` alone cannot
        add teams.
        """
        actor = self._actor(request)
        area = catalogue.ACTION_AREA[self.tenant_action]
        modes = modes_for(actor)
        return frozenset(
            league_id
            for league_id in site_leagues(actor)
            if modes.get((f"league:{league_id}", area), OFF) == ON
            and may_action(request, self.tenant_action, league_id)
        )

    def configurable_leagues(self, request) -> frozenset:
        """Leagues a foreign reference may name (D31): own ones, or any for a
        system admin (its platform grant answers ``may`` for every league)."""
        editable = self.editable_leagues(request)
        actor = self._actor(request)
        if not any(held.preset == "SYSTEM_ADMIN" for held in grants_for(actor)):
            return editable
        return frozenset(
            league_id
            for league_id in League.objects.values_list("pk", flat=True)
            if may_action(request, self.tenant_action, league_id)
        )

    def may(self, request, league_id) -> bool:
        """``tenant_action`` on that league, through its area's switch."""
        return may_action(request, self.tenant_action, league_id)

    # --- how a row reaches its league (subclass hooks) -----------------
    def object_league_ids(self, obj) -> frozenset:
        league_id = obj.league_id
        return frozenset() if league_id is None else frozenset({league_id})

    def tenant_queryset(self, queryset, league_ids):
        return queryset.filter(league_id__in=league_ids)

    def can_delete(self, request, obj) -> bool:
        return True

    # --- permissions ----------------------------------------------------
    def has_module_permission(self, request):
        return bool(self.site_leagues(request))

    def has_view_permission(self, request, obj=None):
        if obj is None:
            return bool(self.site_leagues(request))
        return bool(self.object_league_ids(obj) & self.site_leagues(request))

    def has_add_permission(self, request):
        return bool(self.editable_leagues(request))

    def has_change_permission(self, request, obj=None):
        if obj is None:
            return bool(self.editable_leagues(request))
        return any(
            self.may(request, league_id) for league_id in self.object_league_ids(obj)
        )

    def has_delete_permission(self, request, obj=None):
        if obj is None:
            return bool(self.editable_leagues(request))
        return self.has_change_permission(request, obj) and self.can_delete(
            request, obj
        )

    # --- deletes ----------------------------------------------------------
    def get_actions(self, request, action_location=ActionLocation.CHANGE_LIST):
        """Replace the bulk delete: Django's action checks no single object.

        ``delete_selected`` only asks ``has_delete_permission(request)``, so a
        shared ruleset or a current-season SLT row would slip through the
        per-object rule. The replacement checks every selected row first.
        """
        actions = super().get_actions(request, action_location=action_location)
        actions.pop("delete_selected", None)
        if self.has_delete_permission(request):
            actions["delete_selected"] = (
                _delete_selected_checked,
                "delete_selected",
                _("access.admin.delete_selected"),
            )
        return actions

    # --- reads ----------------------------------------------------------
    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        league_ids = self.site_leagues(request)
        if not league_ids:
            return queryset.none()
        return self.tenant_queryset(queryset, league_ids)

    # --- writes ---------------------------------------------------------
    def guard(self, request, obj, form, change):
        """Refuse a write outside this admin's editable leagues.

        The change form's FK choices are narrowed below, but a forged POST must
        not reach another league's row either. Subclasses extend this.
        """
        leagues = self.editable_leagues(request)
        if not (self.object_league_ids(obj) & leagues):
            raise PermissionDenied(REFUSED_DETAIL)

    def save_model(self, request, obj, form, change):
        self.guard(request, obj, form, change)
        super().save_model(request, obj, form, change)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "league":
            kwargs["queryset"] = League.objects.filter(
                pk__in=self.editable_leagues(request)
            ).order_by("name")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


# --- league_table models ------------------------------------------------


class TieBreakInline(TabularInline):
    """The ruleset's tie-break steps. Editable exactly when its ruleset is."""

    model = LeagueRulesetTieBreak
    extra = 0

    def has_view_permission(self, request, obj=None):
        return obj is not None and _ruleset_editable(request, obj)

    def has_add_permission(self, request, obj=None):
        return obj is not None and _ruleset_editable(request, obj)

    def has_change_permission(self, request, obj=None):
        return obj is not None and _ruleset_editable(request, obj)

    def has_delete_permission(self, request, obj=None):
        return obj is not None and _ruleset_editable(request, obj)


def _ruleset_editable(request, ruleset) -> bool:
    """The ruleset's league is configurable here (a shared one never is)."""
    return may_action(request, CONFIG_ACTION, ruleset.league_id)


class LeagueRulesetAdmin(TenantModelAdmin):
    list_display = ("name", "league", "shared")
    list_display_links = ("name",)
    list_filter = ("league",)
    list_select_related = ("league",)
    search_fields = ("name",)
    inlines = [TieBreakInline]
    actions = ("copy_to_my_league",)

    def tenant_queryset(self, queryset, league_ids):
        # Shared defaults (league NULL) stay visible, read-only (D31).
        return queryset.filter(Q(league_id__in=league_ids) | Q(league__isnull=True))

    def has_view_permission(self, request, obj=None):
        if obj is None:
            return bool(self.site_leagues(request))
        if obj.league_id is None:
            return bool(self.site_leagues(request))
        return super().has_view_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.league_id is None:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.league_id is None:
            return False
        return super().has_delete_permission(request, obj)

    @admin.display(boolean=True, description=gettext_lazy("access.admin.shared"))
    def shared(self, obj):
        return obj.league_id is None

    @admin.action(description=gettext_lazy("access.admin.copy_to_my_league"))
    def copy_to_my_league(self, request, queryset):
        leagues = sorted(self.editable_leagues(request))
        if len(leagues) != 1:
            self.message_user(
                request,
                _("access.admin.copy_needs_one_league"),
                messages.ERROR,
            )
            return
        league = League.objects.get(pk=leagues[0])
        copied = 0
        for source in queryset.filter(league__isnull=True).prefetch_related(
            "leaguerulesettiebreak_set"
        ):
            copied_fields = {
                field.name: getattr(source, field.name)
                for field in LeagueRuleset._meta.concrete_fields
                if field.name not in ("id", "name", "league")
            }
            copy = LeagueRuleset.objects.create(
                league=league,
                name=self._copy_name(source, league),
                **copied_fields,
            )
            for step in source.leaguerulesettiebreak_set.all():
                LeagueRulesetTieBreak.objects.create(
                    ruleset=copy,
                    step=step.step,
                    order=step.order,
                    sort_order=step.sort_order,
                )
            copied += 1
        self.message_user(
            request,
            ngettext(
                "access.admin.copied_one",
                "access.admin.copied_other",
                copied,
            )
            % {"count": copied, "league": league.name},
            messages.SUCCESS if copied else messages.WARNING,
        )

    @staticmethod
    def _copy_name(source, league) -> str:
        base = f"{source.name} ({league.name})"
        name, suffix = base[:50], 2
        while LeagueRuleset.objects.filter(name=name).exists():
            tail = f" {suffix}"
            name = base[: 50 - len(tail)] + tail
            suffix += 1
        return name


class LeagueGroupAdmin(TenantModelAdmin):
    list_display = ("league", "season", "name")
    list_filter = ("league",)
    list_select_related = ("league", "season")
    search_fields = ("name",)


class LeagueSeasonConfigAdmin(TenantModelAdmin):
    form = LeagueSeasonConfigForm
    list_display = ("league", "season", "ruleset", "current")
    list_filter = ("league",)
    list_select_related = ("league", "season", "ruleset")
    ordering = ("league__name", "-season__slug")

    @admin.display(boolean=True, description="aktuelle Saison")
    def current(self, obj):
        return obj.current_for_league == obj.league_id

    def can_delete(self, request, obj):
        """D10: deleting a forward override row would roll the season back."""
        if obj.current_for_league is None:
            return True
        derived = derived_current_season(obj.league)
        return not (derived is not None and obj.season.slug > derived.slug)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "ruleset":
            kwargs["queryset"] = LeagueRuleset.objects.filter(
                Q(league_id__in=self.editable_leagues(request)) | Q(league__isnull=True)
            )
            kwargs["required"] = False
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def guard(self, request, obj, form, change):
        super().guard(request, obj, form, change)
        gamedays = form.cleaned_data.get("exclude_gamedays")
        if gamedays is not None:
            for gameday in gamedays:
                if (
                    gameday.league_id != obj.league_id
                    or gameday.season_id != obj.season_id
                ):
                    raise PermissionDenied(REFUSED_DETAIL)


class OverrideOfficialGamedaySettingAdmin(TenantModelAdmin):
    form = OverrideOfficialGamedaySettingForm
    list_display = ("league_season_config", "gameday")
    list_select_related = ("league_season_config__league", "gameday")
    raw_id_fields = ("gameday",)

    def object_league_ids(self, obj):
        return frozenset({obj.league_season_config.league_id})

    def tenant_queryset(self, queryset, league_ids):
        return queryset.filter(league_season_config__league_id__in=league_ids)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "league_season_config":
            kwargs["queryset"] = LeagueSeasonConfig.objects.filter(
                league_id__in=self.editable_leagues(request)
            ).select_related("league", "season")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def guard(self, request, obj, form, change):
        super().guard(request, obj, form, change)
        config = obj.league_season_config
        if (
            obj.gameday.league_id != config.league_id
            or obj.gameday.season_id != config.season_id
        ):
            raise PermissionDenied(REFUSED_DETAIL)


class TeamPointAdjustmentsAdmin(TenantModelAdmin):
    list_display = ("league_season_config", "team", "sum_points")
    list_select_related = ("league_season_config__league", "team")
    raw_id_fields = ("team",)

    def object_league_ids(self, obj):
        return frozenset({obj.league_season_config.league_id})

    def tenant_queryset(self, queryset, league_ids):
        return queryset.filter(league_season_config__league_id__in=league_ids)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "league_season_config":
            kwargs["queryset"] = LeagueSeasonConfig.objects.filter(
                league_id__in=self.editable_leagues(request)
            ).select_related("league", "season")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def guard(self, request, obj, form, change):
        super().guard(request, obj, form, change)
        config = obj.league_season_config
        if obj.team_id not in teams_for(config.league_id, config.season_id).values_list(
            "pk", flat=True
        ):
            raise PermissionDenied(REFUSED_DETAIL)


# --- gamedays models ----------------------------------------------------


class SeasonLeagueTeamAdmin(TenantModelAdmin):
    list_display = ("league", "season", "team_count")
    list_filter = ("league",)
    list_select_related = ("league", "season")
    filter_horizontal = ("teams",)

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .annotate(team_count=Count("teams", distinct=True))
        )

    @admin.display(description="Teams", ordering="team_count")
    def team_count(self, obj):
        return obj.team_count

    def can_delete(self, request, obj):
        """D31: removing an SLT row is ``SYSTEM_ADMIN`` only.

        Every row of a league is its current or a past season (a newer row
        *becomes* the current season), so a league admin may never delete one;
        the computed current season cannot be rolled back.
        """
        return decide(self._actor(request), "platform.configure", legacy=lambda: False)

    def guard(self, request, obj, form, change):
        super().guard(request, obj, form, change)
        teams = list(form.cleaned_data.get("teams") or ())
        derived = current_season(obj.league_id)
        if derived is not None and obj.season.slug < derived.slug:
            raise PermissionDenied(REFUSED_DETAIL)  # a past season is history
        if change:
            held = set(
                SeasonLeagueTeam.teams.through.objects.filter(
                    seasonleagueteam=obj
                ).values_list("team_id", flat=True)
            )
            removed = held - {team.pk for team in teams}
            if removed:
                if not teams:
                    raise PermissionDenied(REFUSED_DETAIL)  # emptying (D31)
                if self._has_played(obj, removed):
                    raise PermissionDenied(REFUSED_DETAIL)
        # D31: a team whose current league is another league needs that
        # league's admin (or a system admin).
        configurable = self.configurable_leagues(request)
        for team in teams:
            foreign = current_league_ids(team) - {obj.league_id}
            if foreign - configurable:
                raise PermissionDenied(REFUSED_DETAIL)

    @staticmethod
    def _has_played(obj, team_ids) -> bool:
        return (
            Gameinfo.objects.filter(
                gameday__season=obj.season_id, gameday__league_id=obj.league_id
            )
            .filter(Q(gameresult__team_id__in=team_ids) | Q(officials_id__in=team_ids))
            .exists()
        )


class TeamAdminForm(forms.ModelForm):
    """Create/rename a team; on create it enters the league's current season.

    A Spielgemeinschaft is marked explicitly (``is_sg``) and names 2-5 member
    clubs in ``sg_clubs``; its ``Team.club`` stays unset and its logo never
    falls back to a single member club's logo.
    """

    league = forms.ModelChoiceField(
        queryset=League.objects.none(),
        label=gettext_lazy("Liga"),
        help_text=gettext_lazy(
            "Das Team wird der aktuellen Saison dieser Liga zugeordnet."
        ),
    )
    sg_clubs = forms.ModelMultipleChoiceField(
        queryset=Club.objects.none(),
        required=False,
        label=gettext_lazy("access.admin.sg_clubs"),
    )

    class Meta:
        model = Team
        fields = (
            "name",
            "description",
            "location",
            "logo",
            "is_sg",
            "sg_clubs",
        )

    def clean(self):
        cleaned = super().clean()
        league = cleaned.get("league")
        if league is not None and current_season(league) is None:
            raise forms.ValidationError(
                f"{league.name} hat keine Saison mit einer Teamzuordnung; "
                "das Team kann nicht zugeordnet werden."
            )
        is_sg = cleaned.get("is_sg")
        clubs = list(cleaned.get("sg_clubs") or ())
        if is_sg:
            if self.instance.pk and self.instance.club_id is not None:
                self.add_error(
                    "is_sg",
                    gettext_lazy("access.admin.sg_team_has_club"),
                )
            else:
                try:
                    validate_sg_clubs(clubs)
                except SGError as error:
                    self.add_error("sg_clubs", error)
        elif clubs:
            self.add_error(
                "sg_clubs",
                gettext_lazy("access.admin.sg_clubs_require_sg"),
            )
        return cleaned


class TeamAdmin(TenantModelAdmin):
    """D40: create, rename and set the logo of the league's teams.

    Deleting a team is not part of ``team.manage`` (and would need the SLT and
    roster consequences checked); only the platform admin removes teams.
    """

    tenant_action = TEAM_ACTION
    form = TeamAdminForm
    list_display = ("name", "description", "location")
    search_fields = (
        "name",
        "description",
        "display_name",
        "name_history__description",
        "name_history__name",
    )

    def object_league_ids(self, obj):
        return current_league_ids(obj)

    def tenant_queryset(self, queryset, league_ids):
        return queryset.filter(seasonleagueteam__league_id__in=league_ids).distinct()

    def has_view_permission(self, request, obj=None):
        if obj is None:
            return bool(self.site_leagues(request))
        return bool(self.object_league_ids(obj) & self.site_leagues(request))

    def has_delete_permission(self, request, obj=None):
        return False  # D40: create, rename and logo only

    def get_fields(self, request, obj=None):
        fields = list(super().get_fields(request, obj))
        if obj is not None and "league" in fields:
            fields.remove("league")
        return fields

    def get_form(self, request, obj=None, change=False, **kwargs):
        form_class = super().get_form(request, obj, change, **kwargs)
        league_ids = self.editable_leagues(request)

        class BoundForm(form_class):
            def __init__(self, *args, **inner_kwargs):
                super().__init__(*args, **inner_kwargs)
                self.fields["league"].queryset = League.objects.filter(
                    pk__in=league_ids
                ).order_by("name")
                self.fields["league"].required = self.instance.pk is None
                club_filter = Q(teams__seasonleagueteam__league_id__in=league_ids)
                if self.instance.pk:
                    # keep the SG's current member clubs editable even when one
                    # no longer has a team in an editable league
                    club_filter |= Q(
                        pk__in=self.instance.sg_clubs.values_list("pk", flat=True)
                    )
                self.fields["sg_clubs"].queryset = (
                    Club.objects.filter(club_filter).distinct().order_by("name")
                )
                if self.instance.pk:
                    # renaming never moves a team between leagues (D40/D31)
                    self.fields.pop("league", None)

        return BoundForm

    def guard(self, request, obj, form, change):
        if change:
            if not (self.object_league_ids(obj) & self.editable_leagues(request)):
                raise PermissionDenied(REFUSED_DETAIL)
            return
        league = form.cleaned_data.get("league")
        if league is None or league.pk not in self.editable_leagues(request):
            raise PermissionDenied(REFUSED_DETAIL)

    def save_model(self, request, obj, form, change):
        self.guard(request, obj, form, change)
        super().save_model(request, obj, form, change)
        clubs = list(form.cleaned_data.get("sg_clubs") or ())
        if obj.is_sg or clubs or change:
            set_sg_clubs(obj, clubs, actor=request.user)
        if change:
            return
        league = form.cleaned_data["league"]
        row, _unused = SeasonLeagueTeam.objects.get_or_create(
            season=current_season(league), league=league
        )
        row.teams.add(obj)


# --- verification (passcheck) and roster models -------------------------


class EligibilityRuleAdmin(TenantModelAdmin):
    list_display = ("league", "max_gamedays", "minimum_player_strength")
    list_filter = ("league",)
    list_select_related = ("league",)
    filter_horizontal = ("eligible_in",)

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "eligible_in":  # pragma: no branch -- the model's only m2m
            # D31: naming another league needs that league's admin.
            kwargs["queryset"] = League.objects.filter(
                pk__in=self.configurable_leagues(request)
            ).order_by("name")
        return super().formfield_for_manytomany(db_field, request, **kwargs)

    def guard(self, request, obj, form, change):
        super().guard(request, obj, form, change)
        configurable = self.configurable_leagues(request)
        named = form.cleaned_data.get("eligible_in")
        if named is not None and any(league.pk not in configurable for league in named):
            raise PermissionDenied(REFUSED_DETAIL)


class TeamRelationshipAdmin(TenantModelAdmin):
    list_display = ("team", "league")
    list_filter = ("league",)
    list_select_related = ("league", "team")
    filter_horizontal = ("additional_teams", "lower_teams")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "team":
            # the relationship's own team must currently play in one of the
            # actor's leagues (D31: no hijacking another league's team)
            league_ids = self.configurable_leagues(request)
            kwargs["queryset"] = Team.objects.filter(
                seasonleagueteam__league_id__in=league_ids
            ).distinct()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name in (
            "additional_teams",
            "lower_teams",
        ):  # pragma: no branch -- TeamRelationship has only these two M2Ms
            league_ids = self.configurable_leagues(request)
            kwargs["queryset"] = Team.objects.filter(
                Q(seasonleagueteam__league_id__in=league_ids)
                | Q(seasonleagueteam__isnull=True)
            ).distinct()
        return super().formfield_for_manytomany(db_field, request, **kwargs)

    def guard(self, request, obj, form, change):
        super().guard(request, obj, form, change)
        configurable = self.configurable_leagues(request)
        if not (current_league_ids(obj.team) & configurable):
            raise PermissionDenied(REFUSED_DETAIL)
        direct_partners = set(form.cleaned_data.get("additional_teams") or ())
        for team in form.cleaned_data.get("additional_teams") or ():
            if current_league_ids(team) - configurable:
                raise PermissionDenied(REFUSED_DETAIL)
        # Club membership is the Verein source of truth: a relationship may
        # only name partner teams of its own team's club.
        if partners_outside_club(obj.team, [team.pk for team in direct_partners]):
            raise PermissionDenied(REFUSED_DETAIL)
        for team in form.cleaned_data.get("lower_teams") or ():
            if team not in direct_partners:
                raise PermissionDenied(REFUSED_DETAIL)


class PlayerAdmin(TenantModelAdmin):
    """The pass-number fix (R4-3): the league office, not only staff.

    ``roster/forms.py`` tells players to mail the league office when their
    pass number is wrong; this is where the office corrects it. The row is
    roster's since the R2 cutover — passcheck's copy is frozen and verification
    reads the roster, so the fix has to land here.
    """

    list_display = ("player_name", "pass_number")
    search_fields = ("person__first_name", "person__last_name", "pass_number")
    list_select_related = ("person",)
    fields = ("pass_number", "foreigner_marker", "has_youth_pass")
    readonly_fields = ("player_name",)

    @admin.display(description="Spieler")
    def player_name(self, obj):
        return f"{obj.person.first_name} {obj.person.last_name}"

    def tenant_queryset(self, queryset, league_ids):
        # D32: only teams whose *current* league is one of these (a player who
        # left with their team is not the league's row any more).
        current = Team.objects.none()
        for league_id in league_ids:
            current = current | teams_currently_in(league_id)
        return queryset.filter(roster_entries__team__in=current).distinct()

    def _leagues_of(self, obj) -> frozenset:
        leagues = set()
        for team_id in Playerlist.objects.filter(player_id=obj.pk).values_list(
            "team_id", flat=True
        ):
            leagues |= current_league_ids(team_id)
        return frozenset(leagues)

    def has_view_permission(self, request, obj=None):
        if obj is None:
            return bool(self.site_leagues(request))
        # a read follows the site gate, as every other registration does
        return bool(self._leagues_of(obj) & self.site_leagues(request))

    def has_change_permission(self, request, obj=None):
        if not self.editable_leagues(request):
            return False
        if obj is None:
            return True
        return any(self.may(request, pk) for pk in self._leagues_of(obj))

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def guard(self, request, obj, form, change):
        if not any(self.may(request, pk) for pk in self._leagues_of(obj)):
            raise PermissionDenied(REFUSED_DETAIL)


# --- registrations ------------------------------------------------------
league_admin_site.register(LeagueRuleset, LeagueRulesetAdmin)
league_admin_site.register(LeagueGroup, LeagueGroupAdmin)
league_admin_site.register(LeagueSeasonConfig, LeagueSeasonConfigAdmin)
league_admin_site.register(
    OverrideOfficialGamedaySetting, OverrideOfficialGamedaySettingAdmin
)
league_admin_site.register(TeamPointAdjustments, TeamPointAdjustmentsAdmin)
league_admin_site.register(SeasonLeagueTeam, SeasonLeagueTeamAdmin)
league_admin_site.register(Team, TeamAdmin)
league_admin_site.register(EligibilityRule, EligibilityRuleAdmin)
league_admin_site.register(TeamRelationship, TeamRelationshipAdmin)
league_admin_site.register(Player, PlayerAdmin)
