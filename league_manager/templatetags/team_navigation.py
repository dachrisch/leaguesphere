"""Team-scoped navigation context (club link, Teams dropdown, Spieltage link)."""

from django import template
from django.db.models import Q, Subquery
from django.urls import reverse

from gamedays.models import Team
from gamedays.models.club import is_dummy_club, is_dummy_location
from gamedays.service.club_visibility import dummy_team_q, public_teams
from gamedays.service.team_urls import team_dashboard_url

register = template.Library()


@register.inclusion_tag("team/team_navigation.html", takes_context=True)
def team_navigation(context, team_id=None, club=None, club_teams=None):
    team_id = team_id or context.get("team_id")
    if not team_id:
        if club is not None:
            teams = (
                list(club_teams)
                if club_teams is not None
                else list(public_teams(club.teams.all()).order_by("description"))
            )
            return {
                "team_id": None,
                "nav_club": club,
                "club_teams": [
                    {
                        "team": team,
                        "url": team_dashboard_url(team, None, club=club),
                        "is_current": False,
                    }
                    for team in teams
                ],
                "nav_club_games_url": reverse(
                    "club-season-games", kwargs={"slug": club.slug}
                ),
            }
        return {"team_id": None}
    same_club = Subquery(Team.objects.filter(pk=team_id).values("club_id")[:1])
    rows = list(
        Team.objects.select_related("club")
        .filter(
            Q(pk=team_id)
            | (Q(club_id__isnull=False, club_id=same_club) & ~dummy_team_q())
        )
        .order_by("description")
    )
    team = next((row for row in rows if row.pk == team_id), None)
    if team is None:
        return {"team_id": None}
    club = team.club if team.club_id else None
    club_teams = (
        [
            row
            for row in rows
            if club is not None
            and row.club_id == club.pk
            and not is_dummy_location(row.location)
            and not is_dummy_club(row.club)
        ]
        if club is not None
        else []
    )
    club_games_url = (
        reverse("club-season-games", kwargs={"slug": club.slug}) if club else ""
    )
    return {
        "team_id": team.pk,
        "nav_team": team,
        "nav_club": club,
        "club_teams": [
            {
                "team": row,
                "url": team_dashboard_url(row, None, club=club),
                "is_current": row.pk == team.pk,
            }
            for row in club_teams
        ],
        "nav_club_games_url": club_games_url,
    }
