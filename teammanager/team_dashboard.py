"""The public team dashboard at ``/club/<slug>/team/<pk>/list/season/<id>/`` (#3370).

One public page per team: header, live ticker, key figures, the roster tabs
(players, sideline, Officials), upcoming and past gamedays and the league table.
Public read with the roster guest masking rule;
roster edit controls stay behind ``roster.edit``.
"""

import re

from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.http import require_safe

from core.authz import decide
from core.authz.views import actor_for
from gamedays.models import Club, Season, SeasonLeagueTeam, Team
from gamedays.models.club import is_dummy_club
from gamedays.service import liveticker_hooks
from gamedays.service.club_metrics import club_team_queryset
from gamedays.service.club_visibility import exclude_dummy_teams
from gamedays.service.fan_display import team_display_label
from gamedays.service.flagfun_service import (
    active_registrations_for_team,
    can_register_team,
)
from gamedays.service.season import current_league_ids
from gamedays.service.sg_service import team_belongs_to_club
from gamedays.service.team_permission import PermissionHelper
from gamedays.service.team_urls import canonical_club_for_team, team_dashboard_url
from roster.constants import ROSTER_TEAM_GAMEDAYS, ROSTER_TEAM_GAMEDAYS_FOR_SEASON
from roster.service.roster_authz import roster_league_edit_allowed
from roster.service.roster_service import RosterService
from teammanager.club_detail import _live_game_cards
from teammanager.team_dashboard_data import (
    build_gameday_context,
    build_officials_context,
    build_standings,
    season_year,
    team_league_badges,
)


def _load_club(slug) -> Club:
    club = get_object_or_404(Club.objects.select_related("association"), slug=slug)
    if is_dummy_club(club):
        raise Http404("club not found")
    return club


def _load_team(pk) -> Team:
    team = (
        exclude_dummy_teams(Team.objects.select_related("club", "association"))
        .filter(pk=pk)
        .first()
    )
    if team is None:
        raise Http404("team not found")
    return team


@require_safe
def team_dashboard(request, slug, pk, season_id=None):
    """Public team dashboard: anyone may read the guest-masked page for a club team.

    Roster edit controls stay behind ``roster.edit``.
    """
    team = _load_team(pk)
    club = _load_club(slug)
    if not team_belongs_to_club(team, club):
        raise Http404("team not found")
    season = get_object_or_404(Season, pk=season_id) if season_id is not None else None
    user_permission = PermissionHelper.get_user_request_permission(request, team.pk)
    roster_context = RosterService(user_permission=user_permission).get_roster(
        team.pk, season
    )
    roster_context.pop("team_row", None)
    selected = roster_context["season"]
    league_ids = current_league_ids(team.pk)
    roster_context["can_manage_bans"] = roster_league_edit_allowed(
        request, min(league_ids) if league_ids else None
    )
    actor, league = actor_for(request)
    allow_edit = decide(
        actor,
        "roster.edit",
        team,
        league,
        legacy=user_permission.is_user_or_staff,
    )
    flagfun_registrations = list(
        active_registrations_for_team(team)
        .prefetch_related(None)
        .values("tournament_name", "date_from", "date_to", "is_international")
    )
    can_flagfun_register = can_register_team(actor, team)
    memberships = (
        list(
            SeasonLeagueTeam.objects.filter(teams=team, season=selected)
            .select_related("league", "season")
            .order_by("league__name")
        )
        if selected is not None
        else []
    )
    gamedays = build_gameday_context(team, selected)
    officials = build_officials_context(team, request, season_year(selected))
    canonical_club = canonical_club_for_team(team)
    seasons = roster_context["seasons"]
    season_links = [
        {
            "season": season_item,
            "url": team_dashboard_url(
                team, season_item.pk, club=canonical_club or club
            ),
            "active": selected is not None and season_item.pk == selected.pk,
        }
        for season_item in seasons
    ]
    canonical_url = team_dashboard_url(
        team,
        selected.pk if selected is not None else None,
        club=canonical_club or club,
    )
    team_gamedays_url = (
        reverse(
            ROSTER_TEAM_GAMEDAYS_FOR_SEASON,
            kwargs={"pk": team.pk, "season_id": selected.pk},
        )
        if selected is not None
        else reverse(ROSTER_TEAM_GAMEDAYS, kwargs={"pk": team.pk})
    )
    nav_teams = [
        {
            "team": nav_team,
            "url": team_dashboard_url(nav_team, None, club=club),
            "is_current": nav_team.pk == team.pk,
        }
        for nav_team in club_team_queryset(club)
    ]
    calendar_url = liveticker_hooks.team_calendar_url(team.pk)
    context = {
        **roster_context,
        "pk": team.pk,
        "team_id": team.pk,
        "team_model": team,
        "team_display_name": team_display_label(team),
        "team_logo": team.display_logo,
        "category_badge": team.category_badge,
        "club": club,
        "club_url": reverse("club-detail", kwargs={"slug": club.slug}),
        "team_gamedays_url": team_gamedays_url,
        "club_nav_teams": nav_teams,
        "association": club.association or team.association,
        "canonical_url": canonical_url,
        "season_links": season_links,
        "calendar_url": calendar_url,
        "webcal_url": re.sub(r"^https?:", "webcal:", calendar_url),
        "allow_edit": allow_edit,
        "league_badges": team_league_badges(memberships),
        "metrics": {
            "officials": officials["valid_officials"],
            "players": len(roster_context["team"]["roster"]),
            "gamedays": gamedays["gameday_count"],
            "games_played": gamedays["games_played"],
        },
        "live_games": _live_game_cards([team.pk]),
        "officials": officials,
        "gamedays": gamedays,
        "next_gameday": gamedays["upcoming"][0] if gamedays["upcoming"] else None,
        "standings": build_standings(team, memberships),
        "flagfun_registrations": flagfun_registrations,
        "can_flagfun_register": can_flagfun_register,
    }
    return render(request, "team_dashboard.html", context)


team_dashboard.public_read = True
