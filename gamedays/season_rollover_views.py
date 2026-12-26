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
from functools import lru_cache

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.functional import SimpleLazyObject, cached_property
from django.utils.translation import gettext as _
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
from .models import Gameinfo, League, Season, SeasonLeagueTeam
from .service.club_visibility import exclude_dummy_teams
from .service.league_readiness import missing_setup
from .service.season import current_league_ids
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

    def may_add(self, team, league, held=frozenset()) -> bool:
        """D31: may ``team`` go into ``league``'s row?

        A team whose current league (D32) is another league needs
        ``team.manage`` on that team (its league's admin, a system admin);
        a team already in the row, a team of this league and a team never
        assigned are judged by the page's own ``league.configure``. The
        object is built lazily: with ``gamedays`` off nowhere is a team looked
        up. While the team's league is off, ``is_staff`` decides for a team of
        another league, as today.
        """

        @lru_cache(maxsize=None)
        def foreign():
            if team.pk in held:
                return None  # already in this row: nothing is pulled in
            leagues = current_league_ids(team)
            return team if leagues and league.pk not in leagues else None

        staff = self.request.user.is_staff
        return decide(
            authz_actor(self.request),
            "team.manage",
            SimpleLazyObject(foreign),
            # staff never look the team up; anyone else may add a team that
            # is not another league's (the page's league.configure decided)
            legacy=lambda: staff or foreign() is None,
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
        context["action_label"] = _("gamedays.season.create_action")
        context["cancel_url"] = reverse(LEAGUE_SEASON_LIST)
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(
            self.request,
            _("gamedays.season.created") % {"name": self.object.name},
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
        context["action_label"] = _("gamedays.season.rename_action")
        context["cancel_url"] = reverse(LEAGUE_SEASON_LIST)
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(
            self.request, _("gamedays.season.saved") % {"name": self.object.name}
        )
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

        real_teams = list(exclude_dummy_teams().order_by("description"))
        real_ids = {team.pk for team in real_teams}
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
                    # placeholders ("Gewinner HF1") are not offered; one that is
                    # assigned already stays visible, or saving would drop it
                    "team_options": [t for t in teams if t.pk not in real_ids]
                    + real_teams,
                }
            )
        gaps = missing_setup(
            self.request, [row["league"] for row in rows if row["teams"]], season
        )
        for row in rows:
            row["missing_setup"] = gaps.get(row["league"].pk, [])

        context.update(
            {
                "season": season,
                "rows": rows,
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
            source = (
                Season.objects.filter(pk=source_id).exclude(pk=season.pk).first()
                if source_id.isdecimal()
                else None
            )
            if source is None:
                messages.error(request, _("gamedays.season.source_not_found"))
                return redirect(
                    reverse(LEAGUE_SEASON_LEAGUE_SETUP, kwargs={"pk": season.pk})
                )
        else:
            source = previous_season(season)
            if source is None:
                messages.warning(
                    request,
                    _("gamedays.season.no_previous_season"),
                )
                return redirect(
                    reverse(LEAGUE_SEASON_LEAGUE_SETUP, kwargs={"pk": season.pk})
                )

        actor = authz_actor(request)
        # the legacy staff shortcut covers the whole season only while every
        # league is configurable that way (every league off): a league that is
        # on ignores is_staff, so a mixed rollout copies per league (C-51)
        whole = decide(
            actor,
            "platform.configure",
            legacy=lambda: request.user.is_staff and self.configures_every_league,
        )
        leagues = self.all_leagues if whole else self.configurable_leagues
        if not whole and not self.copies_no_foreign_team(source, season, leagues):
            raise PermissionDenied(REFUSED_DETAIL)  # nothing written yet
        audited = write_audit_applies(actor, "league.configure")
        # the copy and its audit rows (D5) commit together; while nothing can
        # be audited the copy runs on its own transaction, as before
        with transaction.atomic() if audited else nullcontext():
            summary = copy_league_teams(
                source, season, leagues=None if whole else leagues
            )
            if audited:
                for league in leagues:
                    if league.pk in summary.created_leagues:
                        audit_write(actor, "league.configure", league)
        messages.success(
            request,
            _("gamedays.season.copy_summary")
            % {
                "created": summary.created,
                "skipped": summary.skipped,
                "source": source.name,
            },
        )
        return redirect(reverse(LEAGUE_SEASON_LEAGUE_SETUP, kwargs={"pk": season.pk}))

    def copies_no_foreign_team(self, source, season, leagues) -> bool:
        """D31 for a league admin's copy: no source team that plays in another
        league now may come along. A league whose target row exists is skipped
        by the copy, so it is not guarded either: a copy that writes nothing
        passes. Costs the source rows and their teams, plus a team's current
        leagues where its league is live."""
        rows = (
            SeasonLeagueTeam.objects.filter(season=source, league__in=leagues)
            .exclude(
                league__in=SeasonLeagueTeam.objects.filter(season=season).values(
                    "league"
                )
            )
            .prefetch_related("teams")
        )
        return all(
            self.may_add(team, row.league) for row in rows for team in row.teams.all()
        )


class SeasonLeagueTeamAssignView(LeagueSetupMixin, View):
    """Manual per-league team assignment. Updates an existing row instead of
    creating a second one for the same (season, league).

    ``league.configure`` on the URL's league, plus the D31 guards once the
    switches are on: a team whose current league (D32) is another league
    needs ``team.manage`` on that team (its league's admin or a system
    admin); emptying the row or taking out a team that has played is
    ``platform.configure``. A team that was never assigned is free, and a
    team without a game here yet may be taken out by the league admin."""

    def get(self, request, *args, **kwargs):
        return redirect(
            reverse(LEAGUE_SEASON_LEAGUE_SETUP, kwargs={"pk": self.kwargs["pk"]})
        )

    def post(self, request, *args, **kwargs):
        season = get_object_or_404(Season, pk=self.kwargs["pk"])
        league = get_object_or_404(League, pk=self.kwargs["league_pk"])
        setup_url = reverse(LEAGUE_SEASON_LEAGUE_SETUP, kwargs={"pk": season.pk})
        if league not in self.configurable_leagues:
            raise PermissionDenied(REFUSED_DETAIL)

        form = SeasonLeagueTeamAssignForm(request.POST)
        if not form.is_valid():
            messages.error(
                request,
                _("gamedays.season.team_selection_not_saved") % {"league": league.name},
            )
            return redirect(setup_url)

        teams = list(form.cleaned_data["teams"])
        if not self.d31_allows(season, league, teams):
            raise PermissionDenied(REFUSED_DETAIL)  # nothing written yet

        with audited_write(request, "league.configure", league) as write:
            if write.atomic:
                assignment = self.row_in_transaction(season, league)
            else:
                # get_or_create: a concurrent request (double click) that
                # created the row first is read back instead of hitting the
                # unique constraint (R2-1).
                assignment, _created = SeasonLeagueTeam.objects.get_or_create(
                    season=season, league=league
                )
            assignment.teams.set(teams)
        messages.success(
            request, _("gamedays.season.teams_saved") % {"league": league.name}
        )
        return redirect(setup_url)

    @staticmethod
    def row_in_transaction(season, league):
        """The row inside the audit's transaction, without a gap lock (C-51).

        Insert-or-skip, as ``copy_league_teams`` does: the insert runs in a
        savepoint, and the unique check sees a row a double click committed
        meanwhile, where a plain read would use the transaction's snapshot
        (REPEATABLE READ). Only then is the row read, with a locking read that
        sees the committed row and locks just that row.
        """
        try:
            with transaction.atomic():
                return SeasonLeagueTeam.objects.create(season=season, league=league)
        except IntegrityError:
            return SeasonLeagueTeam.objects.select_for_update().get(
                season=season, league=league
            )

    def d31_allows(self, season, league, teams) -> bool:
        """The cross-league guards (D31), each ``is_staff`` while its switch is off.

        Every team must be ``may_add``-able. D31 keeps *deleting or emptying*
        a row of the current or a past season for the system admin
        (``platform.configure``), so the computed current season cannot be
        rolled back. Taking one team out rewrites no history as long as that
        team has no game in this league and season yet: the league admin may
        (a team that withdrew right after the copy). Emptying the row, or
        taking out a team that has played, stays ``platform.configure``.
        """
        held = set(  # the row's teams now, without loading the row (1 query)
            SeasonLeagueTeam.teams.through.objects.filter(
                seasonleagueteam__season=season, seasonleagueteam__league=league
            ).values_list("team_id", flat=True)
        )
        if not all(self.may_add(team, league, held) for team in teams):
            return False
        removed = held - {team.pk for team in teams}
        if teams and not removed:
            return True
        # no teams at all empties the row, or creates an empty one that would
        # become the league's current season (C-51): platform.configure
        if teams and not self.has_played(season, league, removed):
            return True  # the page's league.configure decided
        return decide(
            authz_actor(self.request),
            "platform.configure",
            legacy=lambda: self.request.user.is_staff,
        )

    @staticmethod
    def has_played(season, league, team_ids) -> bool:
        """Any of the teams on a game of this league and season (1 query)."""
        return (
            Gameinfo.objects.filter(gameday__season=season, gameday__league=league)
            .filter(Q(gameresult__team__in=team_ids) | Q(officials__in=team_ids))
            .exists()
        )
