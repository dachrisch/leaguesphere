"""The team overview at ``/teammanager/`` (clubs and teams a user belongs to).

The list is the union of the teams the actor can manage or belongs to:
league-admin leagues, managed clubs (own and SG co-owned teams), team-scoped
grants and the actor's own team profile.  A league admin defaults to grouping
by league; club/team managers and members default to grouping by club.  SG
teams are listed in one ``Spielgemeinschaften`` group in the club view.
"""

from typing import Dict, List, Set

from django.contrib.auth.views import redirect_to_login
from django.db.models import Q
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views import View

from core.authz import Actor, decide, scopes_for
from core.authz.views import CanRequiredMixin, actor_for
from core.years import parse_year
from gamedays.models import (
    Club,
    League,
    SeasonLeagueTeam,
    Team,
    UserPermissions,
    UserProfile,
)
from gamedays.service.club_visibility import public_teams
from gamedays.service.fan_display import team_display_label
from gamedays.service.season import current_league_ids_by_team, teams_currently_in
from gamedays.service.team_urls import canonical_club_for_team, team_dashboard_url
from league_table.models import LeagueSeasonConfig

MANAGE_ACTIONS = (
    "team.manage",
    "club.manage",
    "roster.read",
    "roster.edit",
    "transfer.approve",
    "people.manage",
)


def _held_scopes(actor: Actor) -> tuple:
    """``(platform, league ids, club ids, team ids)`` where the actor holds a
    team-management action."""
    platform = False
    leagues: Set[int] = set()
    clubs: Set[int] = set()
    teams: Set[int] = set()
    for action in MANAGE_ACTIONS:
        scopes = scopes_for(actor, action)
        platform = platform or scopes.platform
        leagues.update(scopes.league_ids)
        clubs.update(scopes.club_ids)
        teams.update(scopes.team_ids)
    return platform, leagues, clubs, teams


def _profile_teams(user) -> tuple:
    """``(profile team ids, legacy Teammanager team ids)`` of the account."""
    profiles = list(UserProfile.objects.filter(user=user).values_list("pk", "team_id"))
    team_ids = {team_id for _pk, team_id in profiles if team_id is not None}
    profile_ids = [pk for pk, _team_id in profiles]
    if not profile_ids:
        return team_ids, set()
    manager_ids = set(
        UserPermissions.objects.filter(
            user_id__in=profile_ids, permission__name="Teammanager"
        ).values_list("user__team_id", flat=True)
    )
    return team_ids, manager_ids


def _accessible_teams(
    actor: Actor,
    user,
    platform: bool,
    league_ids,
    club_ids,
    grant_team_ids,
    profile_team_ids,
):
    if platform or user.is_superuser:
        return list(
            public_teams(Team.objects.all())
            .select_related("club", "association")
            .prefetch_related("sg_clubs", "name_history")
            .order_by("description", "name")
        )
    ids = set(grant_team_ids) | set(profile_team_ids)
    for league_id in sorted(league_ids):
        ids.update(teams_currently_in(league_id).values_list("pk", flat=True))
    if club_ids:
        ids.update(
            public_teams(
                Team.objects.filter(
                    Q(club_id__in=club_ids) | Q(is_sg=True, sg_clubs__pk__in=club_ids)
                )
            ).values_list("pk", flat=True)
        )
    if not ids:
        return []
    return list(
        public_teams(Team.objects.filter(pk__in=ids))
        .select_related("club", "association")
        .prefetch_related("sg_clubs", "name_history")
        .order_by("description", "name")
    )


def _prime_scope_caches(actor: Actor, teams, current_by_team) -> None:
    """Prime the actor's league/club caches for the per-team decisions."""
    club_leagues: Dict[int, Set[int]] = {}
    for team in teams:
        current = current_by_team.get(team.pk, frozenset())
        actor.cache[("current_leagues", team.pk)] = current
        if team.is_sg:
            team_club_ids = frozenset(club.pk for club in team.sg_clubs.all())
        else:
            team_club_ids = frozenset({team.club_id})
        actor.cache[("team_club_ids", team.pk)] = team_club_ids
        for club_id in team_club_ids:
            club_leagues.setdefault(club_id, set()).update(current)
    for club_id, current in club_leagues.items():
        actor.cache[("club_leagues", club_id)] = frozenset(current)


def _can_move_team(
    actor: Actor,
    team,
    current_leagues,
    team_clubs,
    legacy_staff,
) -> bool:
    """Mirror ``can_request_team_leave_rename`` without per-row queries."""
    if any(
        decide(actor, "club.manage", club, None, legacy=legacy_staff)
        for club in team_clubs
    ):
        return True
    if current_leagues:
        return any(
            decide(
                actor,
                "team.manage",
                League(pk=league_id),
                None,
                legacy=legacy_staff,
            )
            for league_id in current_leagues
        )
    return bool(decide(actor, "team.manage", None, None, legacy=legacy_staff))


def _team_row(actor: Actor, team, legacy, legacy_staff) -> dict:
    current_leagues = actor.cache.get(("current_leagues", team.pk), frozenset())
    canonical_club = canonical_club_for_team(
        team, sg_clubs=team.sg_clubs.all() if team.is_sg else None
    )
    if team.is_sg:
        team_clubs = list(team.sg_clubs.all())
    else:
        team_clubs = [team.club] if team.club_id else []

    can_edit = decide(actor, "roster.edit", team, None, legacy=legacy)
    can_roles = decide(actor, "people.manage", team, None, legacy=lambda: False)
    history_url = ""
    for club in team_clubs:
        if decide(actor, "club.manage", club, None, legacy=legacy_staff):
            history_url = reverse("club-history", kwargs={"slug": club.slug})
            break
    can_move = _can_move_team(actor, team, current_leagues, team_clubs, legacy_staff)
    view_url = (
        team_dashboard_url(team, None, club=canonical_club)
        if canonical_club is not None
        else ""
    )
    edit_url = ""
    if can_edit and canonical_club is not None:
        edit_url = reverse(
            "team-edit",
            kwargs={"slug": canonical_club.slug, "pk": team.pk},
        )
    return {
        "team": team,
        "label": team_display_label(team),
        "view_url": view_url,
        "edit_url": edit_url,
        "history_url": history_url,
        "move_url": (
            reverse("team-leave-rename-create", kwargs={"team_id": team.pk})
            if can_move
            else ""
        ),
        "roles_url": (
            reverse("access-roles-team", kwargs={"pk": team.pk}) if can_roles else ""
        ),
        "current_league_ids": current_leagues,
        "clubs": team_clubs,
    }


def _club_group_actions(actor: Actor, club: Club, legacy_staff) -> dict:
    can_manage = decide(actor, "club.manage", club, None, legacy=legacy_staff)
    can_roles = decide(actor, "people.manage", club, None, legacy=lambda: False)
    return {
        "view_url": reverse("club-detail", kwargs={"slug": club.slug}),
        "edit_url": (
            reverse("club-edit", kwargs={"slug": club.slug}) if can_manage else ""
        ),
        "history_url": (
            reverse("club-history", kwargs={"slug": club.slug}) if can_manage else ""
        ),
        "roles_url": (
            reverse("access-roles-club", kwargs={"pk": club.pk}) if can_roles else ""
        ),
    }


def _league_allows_roles(actor: Actor, league: League) -> bool:
    return bool(decide(actor, "people.manage", league, None, legacy=lambda: False))


def _season_years_by_league(league_ids) -> Dict[int, int]:
    """The current season year of each league (D10) in two flat queries."""
    if not league_ids:
        return {}
    newest: Dict[int, str] = {}
    for league_id, slug in SeasonLeagueTeam.objects.filter(
        league_id__in=league_ids
    ).values_list("league_id", "season__slug"):
        newest[league_id] = max(newest.get(league_id, ""), slug)
    overrides = dict(
        LeagueSeasonConfig.objects.filter(
            current_for_league__in=league_ids
        ).values_list("current_for_league", "season__slug")
    )
    for league_id, slug in overrides.items():
        newest[league_id] = max(newest.get(league_id, ""), slug)
    years: Dict[int, int] = {}
    for league_id, slug in newest.items():
        year = parse_year(slug)
        if year is not None:
            years[league_id] = year
    return years


def _league_groups(actor, rows, leagues, season_years, legacy_staff) -> List[dict]:
    grouped: Dict[tuple, dict] = {}
    for row in rows:
        ids = sorted(
            row["current_league_ids"],
            key=lambda pk: (leagues[pk].name.casefold(), pk),
        )
        if not ids:
            group = grouped.setdefault(
                ("none", 0),
                {
                    "key": "none",
                    "kind": "none",
                    "title": _("teammanager.overview.no_league"),
                    "teams": [],
                },
            )
            group["teams"].append(row)
            continue
        for league_id in ids:
            group = grouped.setdefault(
                ("league", league_id),
                {
                    "key": f"league-{league_id}",
                    "kind": "league",
                    "title": leagues[league_id].name,
                    "league": leagues[league_id],
                    "teams": [],
                },
            )
            group["teams"].append(row)
    groups = sorted(
        grouped.values(),
        key=lambda group: (
            group["kind"] == "none",
            group["title"].casefold(),
        ),
    )
    for group in groups:
        league = group.get("league")
        dashboard_url = report_url = ""
        if league is not None and league.pk in season_years:
            season = season_years[league.pk]
            dashboard_url = reverse(
                "league-gameday-list-and-year-and-league",
                kwargs={"season": season, "league": league.name},
            )
            if decide(actor, "matchreport.read", league, None, legacy=legacy_staff):
                report_url = reverse(
                    "matchreport-gameday-list-and-year-and-league",
                    kwargs={"season": season, "league": league.name},
                )
        group["dashboard_url"] = dashboard_url
        group["report_url"] = report_url
        group["roles_url"] = (
            reverse("access-roles-league", kwargs={"pk": league.pk})
            if league is not None and _league_allows_roles(actor, league)
            else ""
        )
    return groups


def _club_groups(actor, rows, legacy_staff) -> List[dict]:
    grouped: Dict[tuple, dict] = {}
    for row in rows:
        team = row["team"]
        if team.is_sg:
            key = ("sg", 0)
            kind = "sg"
            title = _("teammanager.overview.sg_group")
            club = None
        elif team.club_id:
            key = ("club", team.club_id)
            kind = "club"
            title = team.club.name
            club = team.club
        else:
            key = ("none", 0)
            kind = "none"
            title = _("teammanager.overview.no_club")
            club = None
        group = grouped.setdefault(
            key,
            {
                "key": f"{kind}-{key[1]}" if key[1] else kind,
                "kind": kind,
                "title": title,
                "club": club,
                "teams": [],
            },
        )
        group["teams"].append(row)
    order = {"club": 0, "sg": 1, "none": 2}
    groups = sorted(
        grouped.values(),
        key=lambda group: (order[group["kind"]], group["title"].casefold()),
    )
    for group in groups:
        club = group.get("club")
        if club is None:
            group.update(view_url="", edit_url="", history_url="", roles_url="")
        else:
            group.update(_club_group_actions(actor, club, legacy_staff))
    return groups


class TeamOverviewView(CanRequiredMixin, View):
    """The signed-in actor's team overview; the per-team scopes decide actions.

    ``roster.read`` is the declared read action for the overview (R3-1); the
    view itself filters the actor's teams and decides every action per team.
    """

    can_action = "roster.read"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        return View.dispatch(self, request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        actor, _unused = actor_for(request)
        user = request.user
        platform, league_ids, club_ids, grant_team_ids = _held_scopes(actor)
        profile_team_ids, legacy_manager_ids = _profile_teams(user)
        teams = _accessible_teams(
            actor,
            user,
            platform,
            league_ids,
            club_ids,
            grant_team_ids,
            profile_team_ids,
        )
        current_by_team = current_league_ids_by_team([team.pk for team in teams])
        _prime_scope_caches(actor, teams, current_by_team)

        league_id_set = set()
        for team in teams:
            league_id_set.update(current_by_team.get(team.pk, frozenset()))
        leagues = League.objects.in_bulk(league_id_set) if league_id_set else {}
        legacy_staff = lambda: bool(user.is_staff)
        rows = [
            _team_row(
                actor,
                team,
                lambda team=team: bool(
                    user.is_superuser or team.pk in legacy_manager_ids
                ),
                legacy_staff,
            )
            for team in teams
        ]
        for row in rows:
            row["leagues"] = [
                leagues[pk]
                for pk in sorted(
                    row["current_league_ids"],
                    key=lambda pk: (leagues[pk].name.casefold(), pk),
                )
            ]
        requested = request.GET.get("group")
        default_group = "league" if platform or league_ids else "club"
        group_by = requested if requested in ("league", "club") else default_group
        if group_by == "league":
            season_years = _season_years_by_league(league_id_set)
            groups = _league_groups(actor, rows, leagues, season_years, legacy_staff)
        else:
            groups = _club_groups(actor, rows, legacy_staff)
        return render(
            request,
            "team_overview.html",
            {
                "groups": groups,
                "group_by": group_by,
                "group_options": [
                    {
                        "key": "league",
                        "label": _("teammanager.overview.group_league"),
                        "active": group_by == "league",
                    },
                    {
                        "key": "club",
                        "label": _("teammanager.overview.group_club"),
                        "active": group_by == "club",
                    },
                ],
            },
        )
