"""Player pages: the detail page and the retired games-list redirects.

The detail page is keyed on ``Player`` (the person), so a transfer keeps one
URL. The old ``/roster/player/<playerlist_pk>/games/list/`` page is retired: it
resolves its row to the player and a season and redirects to the equivalent
player/season page (issue #3237).
"""

from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.functional import SimpleLazyObject
from django.views import View

from gamedays.models import Season
from gamedays.permissions import authz_actor
from gamedays.service.team_permission import PermissionHelper
from gamedays.service.team_urls import team_dashboard_url
from roster.constants import (
    ROSTER_LIST,
    ROSTER_PLAYER_DETAIL,
    ROSTER_PLAYER_DETAIL_SEASON,
)
from roster.gates import RosterReadGate
from roster.models import Player, Playerlist
from roster.service.player_detail_service import PlayerDetailService


class PlayerReadMixin:
    """The player, the season and the team a read is decided on, each once."""

    def player(self):
        if not hasattr(self, "_player"):
            self._player = get_object_or_404(
                Player.objects.select_related("person"), pk=self.kwargs["player_id"]
            )
        return self._player

    def service(self):
        """The page's service; the gate and the view share its lookups."""
        if not hasattr(self, "_service"):
            self._service = PlayerDetailService(
                self.player(), actor=authz_actor(self.request)
            )
        return self._service

    def season(self):
        """The requested season, else the current one; ``None`` when unknown."""
        if not hasattr(self, "_season"):
            slug = self.kwargs.get("season_slug")
            if slug is None:
                self._season = self.service().current_season()
            else:
                self._season = Season.objects.filter(slug=slug).first()
        return self._season

    def team(self):
        """The team of the season's header row: the page's decided object."""
        if not hasattr(self, "_team"):
            self._team = self.service().team_for_season(self.season())
        return self._team

    def get_can_object(self):
        return SimpleLazyObject(self.team)


def player_detail_url(player_id, season):
    return reverse(
        ROSTER_PLAYER_DETAIL_SEASON,
        kwargs={"player_id": player_id, "season_slug": season.slug},
    )


class PlayerDetailRedirectView(PlayerReadMixin, RosterReadGate, View):
    """``/roster/player/<player_id>/``: the current or latest season."""

    def get(self, request, **kwargs):
        season = self.season()
        if season is None:
            raise Http404(f"Player {self.player().pk} has no season")
        return redirect(player_detail_url(self.player().pk, season))


class PlayerDetailView(PlayerReadMixin, RosterReadGate, View):
    """``/roster/player/<player_id>/season/<season_slug>/``."""

    template_name = "roster/player_detail.html"

    def get(self, request, player_id, season_slug):
        season = self.season()
        if season is None:
            raise Http404(f"Season {season_slug} does not exist")
        team = self.team()
        service = self.service()
        service.user_permission = PermissionHelper.get_user_request_permission(
            request, team.pk if team is not None else None
        )
        context = service.page(season)
        return render(request, self.template_name, context)


class RosterPlayerGamesRedirect(RosterReadGate, View):
    """Retire the roster-row games list: ``.../games/list/[/<year>/]``.

    The old page was keyed on a ``Playerlist`` row, so a transfer split one
    person across URLs. Both routes now resolve the row to its player and a
    season and redirect to the player/season page; a row without any season
    falls back to its team's roster, which is the only page it had then.
    """

    def row(self):
        if not hasattr(self, "_row"):
            self._row = get_object_or_404(
                Playerlist.objects.select_related("team", "season"),
                pk=self.kwargs["pk"],
            )
        return self._row

    def get_can_object(self):
        return SimpleLazyObject(lambda: self.row().team)

    def season(self):
        year = self.kwargs.get("year")
        if year is not None:
            season = Season.objects.filter(slug=str(year)).first()
            if season is not None:
                return season
        if self.row().season_id:
            return self.row().season
        # A legacy row without a season: the newest gameday it played.
        participation = (
            self.row()
            .roster_participations.select_related("gameday__season")
            .order_by("-gameday__date")
            .first()
        )
        return participation.gameday.season if participation is not None else None

    def get(self, request, **kwargs):
        season = self.season()
        if season is None:
            row = self.row()
            return redirect(team_dashboard_url(row.team, None))
        return redirect(player_detail_url(self.row().player_id, season))
