"""Template tags for canonical team URLs (the public team dashboard, #3370)."""

from django import template

from gamedays.service.team_urls import team_dashboard_url as build_team_url

register = template.Library()


@register.simple_tag
def team_dashboard_url(team, season=None, club=None):
    """The dashboard URL for a Team object (season accepts a Season or id)."""
    season_id = getattr(season, "pk", season)
    return build_team_url(team, season_id, club=club)
