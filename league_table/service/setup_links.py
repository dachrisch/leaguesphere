"""Where a missing league/season configuration is created."""

from core.admin_links import admin_add_url
from league_table.models import LeagueSeasonConfig


def season_config_add_url(request, league, season=None) -> str:
    """The prefilled form, or "" for a user who may not add one."""
    initial = {"league": league.pk}
    if season is not None:
        initial["season"] = season.pk
    return admin_add_url(request, LeagueSeasonConfig, **initial)
