import json

from django.shortcuts import render
from django.views import View

from core.authz.menu import menu_can
from gamedays.models import League, Season
from gamedays.service.builders import TableContextBuilder
from league_table.constants import LEAGUE_TABLE_OVERALL_TABLE_BY_SLUG_AND_LEAGUE
from league_table.service.league_table_service import LeagueTableService
from league_table.service.setup_links import season_config_add_url


class LeagueTableView(View):
    template_name = "leaguetable/overview_table.html"

    def get(self, request, *args, **kwargs):
        league_slug = kwargs.get("league")
        season_slug = kwargs.get("season")
        league_table_service = LeagueTableService.from_league_and_season(
            league_slug, season_slug
        )
        table = league_table_service.get_standing()

        context = {
            "info": TableContextBuilder.build(table),
            "current_season": league_table_service.get_season_name(),
            "current_league": league_slug,
            "current_league_name": league_table_service.get_league_name(),
            "seasons": league_table_service.get_seasons_for_league_slug(league_slug),
            "url_pattern": LEAGUE_TABLE_OVERALL_TABLE_BY_SLUG_AND_LEAGUE,
            # R6-3: the Team-ID column is ``team.manage`` for the table's league
            # (staff while the gamedays area is off). The anonymous pay no
            # rollout lookup.
            "show_team_ids": request.user.is_authenticated
            and menu_can(
                request,
                "team.manage",
                league=getattr(
                    league_table_service.league_season_config, "league", None
                ),
                legacy=lambda: request.user.is_staff,
            ),
        }
        if league_table_service.league_season_config is None:
            context["missing_config"] = self._missing_config(
                request, league_slug, season_slug
            )
        context["league_ld"] = self._build_league_ld(context)
        return render(request, self.template_name, context)

    # noinspection PyMethodMayBeStatic
    def _missing_config(self, request, league_slug, season_slug) -> dict | None:
        """Why there is no table and where to fix it, for whoever may fix it.

        Fans keep the plain "not created yet" text; the anonymous pay no query.
        """
        if not request.user.is_authenticated:
            return None
        league = League.objects.filter(slug=league_slug).first()
        if league is None or not menu_can(
            request,
            "league.configure",
            league=league,
            legacy=lambda: request.user.is_staff,
        ):
            return None
        season = None
        if season_slug is not None:
            season = Season.objects.filter(slug=season_slug).first()
            if season is None:
                return None
        return {
            "league": league,
            "season": season,
            "url": season_config_add_url(request, league, season),
        }

    # noinspection PyMethodMayBeStatic
    def _build_league_ld(self, context: dict) -> str:
        """SportsOrganization JSON-LD so AI agents can cite league and teams."""
        teams = []
        for row in context["info"].get("table", []):
            name = row.get("team__description")
            if isinstance(name, str) and name:
                teams.append({"@type": "SportsTeam", "name": name})
        payload = {
            "@context": "https://schema.org",
            "@type": "SportsOrganization",
            "name": context["current_league_name"] or context["current_league"],
            "sport": "American Flag Football",
        }
        if teams:
            payload["member"] = teams
        return json.dumps(payload)
