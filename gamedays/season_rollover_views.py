"""Season-rollover views, extracted verbatim from ``gamedays.views``.

The names are re-exported from ``gamedays.views`` so ``gamedays/urls.py`` and
any external importer keep resolving them. A sibling module (not a ``views/``
package) avoids shadowing ``gamedays/views.py``.

R3-3: the season table is global (``platform.configure``); a league's
membership in a season (``SeasonLeagueTeam``) is ``league.configure`` on that
league, with the D31 guards on teams of other leagues and on emptying the
current or a past season.
"""

from contextlib import nullcontext

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.functional import SimpleLazyObject, cached_property
from django.views import View
from django.views.generic import CreateView, ListView, TemplateView, UpdateView

from core.authz import (
    REFUSED_DETAIL,
    audit_write,
    decide,
    write_audit_applies,
)
from core.authz.views import CanRequiredMixin

from .constants import (
    LEAGUE_GAMEDAY_CREATE,
    LEAGUE_SEASON_LIST,
    LEAGUE_SEASON_LEAGUE_SETUP,
)
from .permissions import audited_write, authz_actor
from .forms import SeasonForm, SeasonLeagueTeamAssignForm
from .models import League, Season, SeasonLeagueTeam, Team
from .service.season import current_league_ids, current_season
from .service.season_rollover_service import copy_league_teams, previous_season


class GamedayCreateChooserView(LoginRequiredMixin, CanRequiredMixin, TemplateView):
    """The "new gameday" chooser: ``gameday.create`` (R3-3). Without an active
    league no league switch reaches it, so ``is_staff`` keeps deciding."""

    template_name = "gamedays/gameday_create_chooser.html"
    can_action = "gameday.create"

    def legacy_check(self) -> bool:
        return self.request.user.is_staff


class StaffOnlyMixin(LoginRequiredMixin, CanRequiredMixin):
    """A season page: anonymous users go to the login, others get 403.

    Seasons are one table for every league: creating or renaming one is
    ``platform.configure`` (``SYSTEM_ADMIN``), decided by the platform
    ``admin`` switch; until it is on, ``is_staff`` decides.
    """

    can_action = "platform.configure"

    def legacy_check(self) -> bool:
        return self.request.user.is_staff


class LeagueSetupMixin(LoginRequiredMixin, CanRequiredMixin):
    """A rollover page that works per league: ``league.configure`` (R3-3).

    The page opens when the actor may configure at least one league; each
    league is decided on its own switch (``is_staff`` until ``gamedays`` is on
    there), so a league admin sees and changes only their leagues. With every
    league off the answer is ``is_staff`` for all of them, as before. The
    anonymous are sent to the login first; anyone else without a league gets
    the shared 403.
    """

    can_action = "league.configure"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        # no league at all: nothing to configure per league, the legacy rule
        # decides (no league switch can reach an objectless decision)
        allowed = (
            bool(self.configurable_leagues)
            if self.all_leagues
            else self.may_configure(None)
        )
        if not allowed:
            raise PermissionDenied(REFUSED_DETAIL)
        # past the check: View.dispatch, not CanRequiredMixin's single decision
        return View.dispatch(self, request, *args, **kwargs)

    def may_configure(self, league) -> bool:
        return decide(
            authz_actor(self.request),
            "league.configure",
            league,
            legacy=lambda: self.request.user.is_staff,
        )

    @cached_property
    def all_leagues(self):
        return list(League.objects.order_by("name"))

    @cached_property
    def configurable_leagues(self):
        """The leagues the actor may configure, by name (one query, rows cached)."""
        return [league for league in self.all_leagues if self.may_configure(league)]

    @property
    def configures_every_league(self) -> bool:
        return len(self.configurable_leagues) == len(self.all_leagues)


class SeasonListView(LeagueSetupMixin, ListView):
    """The seasons, for whoever configures a league (R3-3).

    The season table is global; a league admin sees every season, with the
    counts limited to the leagues they configure.
    """

    model = Season
    template_name = "gamedays/season/list.html"
    context_object_name = "seasons"

    def get_queryset(self):
        slt = gamedays = None  # every league: the counts as before
        if not self.configures_every_league:
            ids = [league.pk for league in self.configurable_leagues]
            slt = Q(seasonleagueteam__league__in=ids)
            gamedays = Q(gameday__league__in=ids)
        return Season.objects.annotate(
            league_count=Count("seasonleagueteam__league", distinct=True, filter=slt),
            team_count=Count("seasonleagueteam__teams", distinct=True, filter=slt),
            gameday_count=Count("gameday", distinct=True, filter=gamedays),
        ).order_by("-name")


class SeasonCreateView(StaffOnlyMixin, CreateView):
    model = Season
    form_class = SeasonForm
    template_name = "gamedays/season/form.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["action_label"] = "Saison anlegen"
        context["cancel_url"] = reverse(LEAGUE_SEASON_LIST)
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(
            self.request,
            f"Saison „{self.object.name}“ angelegt. Jetzt Ligen und Teams zuordnen.",
        )
        return response

    def get_success_url(self):
        return reverse(LEAGUE_SEASON_LEAGUE_SETUP, kwargs={"pk": self.object.pk})


class SeasonUpdateView(StaffOnlyMixin, UpdateView):
    model = Season
    form_class = SeasonForm
    template_name = "gamedays/season/form.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["action_label"] = "Saison umbenennen"
        context["cancel_url"] = reverse(LEAGUE_SEASON_LIST)
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f"Saison „{self.object.name}“ gespeichert.")
        return response

    def get_success_url(self):
        return reverse(LEAGUE_SEASON_LIST)


class SeasonLeagueTeamSetupView(LeagueSetupMixin, TemplateView):
    """Season rollover: league/team assignment per league for one season.

    Lists only the leagues the actor configures (R3-3)."""

    template_name = "gamedays/season/league_setup.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        season = get_object_or_404(Season, pk=self.kwargs["pk"])

        assignments = {
            assignment.league_id: assignment
            for assignment in SeasonLeagueTeam.objects.filter(season=season)
            .select_related("league")
            .prefetch_related("teams")
            .order_by("league__name")
        }

        rows = []
        for league in self.configurable_leagues:
            assignment = assignments.get(league.pk)
            teams = list(assignment.teams.all()) if assignment is not None else []
            rows.append(
                {
                    "league": league,
                    "assignment": assignment,
                    "teams": teams,
                    "team_ids": {team.pk for team in teams},
                }
            )

        context.update(
            {
                "season": season,
                "rows": rows,
                "all_teams": list(Team.objects.order_by("description")),
                "previous_season": previous_season(season),
                "source_seasons": Season.objects.exclude(pk=season.pk).order_by(
                    "-name"
                ),
                "gameday_create_url": reverse(LEAGUE_GAMEDAY_CREATE),
                "designer_url": (
                    f'{reverse("gameday_designer_app:index")}?season={season.pk}'
                ),
            }
        )
        return context


class SeasonLeagueTeamCopyView(LeagueSetupMixin, View):
    """Copy last season's assignments into this season (idempotent).

    The whole season (every league) is ``platform.configure``; a league admin
    copies only the leagues they configure (R3-3)."""

    def get(self, request, *args, **kwargs):
        return redirect(
            reverse(LEAGUE_SEASON_LEAGUE_SETUP, kwargs={"pk": self.kwargs["pk"]})
        )

    def post(self, request, *args, **kwargs):
        season = get_object_or_404(Season, pk=self.kwargs["pk"])
        source_id = request.POST.get("from_season")

        if source_id:
            source = Season.objects.filter(pk=source_id).exclude(pk=season.pk).first()
            if source is None:
                messages.error(request, "Die gewählte Vorsaison wurde nicht gefunden.")
                return redirect(
                    reverse(LEAGUE_SEASON_LEAGUE_SETUP, kwargs={"pk": season.pk})
                )
        else:
            source = previous_season(season)
            if source is None:
                messages.warning(
                    request,
                    "Keine Vorsaison gefunden – es wurde nichts übernommen.",
                )
                return redirect(
                    reverse(LEAGUE_SEASON_LEAGUE_SETUP, kwargs={"pk": season.pk})
                )

        actor = authz_actor(request)
        whole = decide(
            actor, "platform.configure", legacy=lambda: request.user.is_staff
        )
        leagues = self.all_leagues if whole else self.configurable_leagues
        audited = write_audit_applies(actor, "league.configure")
        # the copy and its audit rows (D5) commit together; while nothing can
        # be audited the copy runs on its own transaction, as before
        with transaction.atomic() if audited else nullcontext():
            summary = copy_league_teams(
                source, season, leagues=None if whole else leagues
            )
            if audited:
                for league in leagues:
                    audit_write(actor, "league.configure", league)
        messages.success(
            request,
            f"{summary.created} Zuordnung(en) übernommen, "
            f"{summary.skipped} übersprungen. (aus {source.name})",
        )
        return redirect(reverse(LEAGUE_SEASON_LEAGUE_SETUP, kwargs={"pk": season.pk}))


class SeasonLeagueTeamAssignView(LeagueSetupMixin, View):
    """Manual per-league team assignment. Updates an existing row instead of
    creating a second one for the same (season, league).

    ``league.configure`` on the URL's league, plus the D31 guards once the
    switches are on: a team whose current league (D32) is another league
    needs ``team.manage`` on that team (its league's admin or a system
    admin), and taking teams out of the current or a past season's row is
    ``platform.configure``. A team that was never assigned is free."""

    def get(self, request, *args, **kwargs):
        return redirect(
            reverse(LEAGUE_SEASON_LEAGUE_SETUP, kwargs={"pk": self.kwargs["pk"]})
        )

    def post(self, request, *args, **kwargs):
        season = get_object_or_404(Season, pk=self.kwargs["pk"])
        league = get_object_or_404(League, pk=self.kwargs["league_pk"])
        setup_url = reverse(LEAGUE_SEASON_LEAGUE_SETUP, kwargs={"pk": season.pk})

        form = SeasonLeagueTeamAssignForm(request.POST)
        if not form.is_valid():
            messages.error(
                request,
                f"Die Teamauswahl für {league.name} konnte nicht gespeichert werden.",
            )
            return redirect(setup_url)

        if league not in self.configurable_leagues:
            raise PermissionDenied(REFUSED_DETAIL)
        teams = list(form.cleaned_data["teams"])
        if not self.d31_allows(season, league, teams):
            raise PermissionDenied(REFUSED_DETAIL)  # nothing written yet

        with audited_write(request, "league.configure", league):
            # get_or_create: a concurrent request (double click) that created
            # the row first is read back instead of hitting the unique
            # constraint (R2-1).
            assignment, _ = SeasonLeagueTeam.objects.get_or_create(
                season=season, league=league
            )
            assignment.teams.set(teams)
        messages.success(request, f"Teams für {league.name} gespeichert.")
        return redirect(setup_url)

    def d31_allows(self, season, league, teams) -> bool:
        """The cross-league guards (D31); each decides ``True`` while off.

        A team is judged on its own current league (D32): ``team.manage`` gets
        the team only when it plays in another league now and is not in this
        row yet; otherwise it gets nothing (no league, so the legacy ``True``
        stands). The object is built lazily, so with ``gamedays`` off
        everywhere no team is looked up.
        """
        actor = authz_actor(self.request)
        held = set(  # the row's teams now, without loading the row (1 query)
            SeasonLeagueTeam.teams.through.objects.filter(
                seasonleagueteam__season=season, seasonleagueteam__league=league
            ).values_list("team_id", flat=True)
        )

        def foreign(team):
            if team.pk in held:
                return None  # already in this row: nothing is pulled in
            leagues = current_league_ids(team)
            return team if leagues and league.pk not in leagues else None

        for team in teams:
            target = SimpleLazyObject(lambda team=team: foreign(team))
            if not decide(actor, "team.manage", target, legacy=lambda: True):
                return False
        removed = held - {team.pk for team in teams}
        if removed and self.is_current_or_past(season, league):
            return decide(actor, "platform.configure", legacy=lambda: True)
        return True

    @staticmethod
    def is_current_or_past(season, league) -> bool:
        """The season is the league's current one (D10) or older."""
        current = current_season(league)
        return current is not None and season.slug <= current.slug
