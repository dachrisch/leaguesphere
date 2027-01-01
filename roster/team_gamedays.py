"""The team's gamedays / games of a season (navigation "Spieltage")."""

import re
from collections import OrderedDict

from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.functional import SimpleLazyObject
from django.views import View

from gamedays.constants import LEAGUE_GAMEDAY_DETAIL
from gamedays.models import Gameday, Gameresult, Season, Team
from gamedays.service import liveticker_hooks
from gamedays.service.team_urls import team_dashboard_url
from roster.constants import (
    ROSTER_TEAM_GAMEDAYS,
    ROSTER_TEAM_GAMEDAYS_FOR_SEASON,
)
from roster.gates import RosterReadGate
from roster.service.roster_season_service import RosterSeasonService


def _score(result):
    return (result.fh or 0) + (result.sh or 0)


class TeamGamedaysView(RosterReadGate, View):
    """``roster/team/<pk>/gamedays/`` and its explicit-season variant."""

    template_name = "roster/team_gamedays.html"

    def get_can_object(self):
        return SimpleLazyObject(
            lambda: Team.objects.filter(pk=self.kwargs["pk"]).first()
        )

    def _team(self):
        return get_object_or_404(
            Team.objects.select_related("club"), pk=self.kwargs["pk"]
        )

    def _seasons_and_selected(self, team):
        seasons = list(RosterSeasonService.seasons_for_team(team))
        season_id = self.kwargs.get("season_id")
        if season_id is not None:
            selected = get_object_or_404(Season, pk=season_id)
            return seasons, selected
        return seasons, RosterSeasonService.current_of(seasons)

    def _league_groups(self, team, season):
        if season is None:
            return []
        results = list(
            Gameresult.objects.filter(team=team, gameinfo__gameday__season=season)
            .exclude(gameinfo__gameday__status=Gameday.STATUS_DRAFT)
            .select_related("gameinfo__gameday__league")
            .order_by(
                "gameinfo__gameday__date",
                "gameinfo__scheduled",
                "gameinfo__field",
                "gameinfo__pk",
            )
        )
        if not results:
            return []
        game_ids = {row.gameinfo_id for row in results}
        by_game = {}
        for other in Gameresult.objects.filter(gameinfo_id__in=game_ids).select_related(
            "team"
        ):
            by_game.setdefault(other.gameinfo_id, []).append(other)
        groups = OrderedDict()
        for row in results:
            game = row.gameinfo
            gameday = game.gameday
            others = by_game.get(game.pk, [])
            opponent = next(
                (
                    other
                    for other in others
                    if other.isHome != row.isHome and other.team_id != row.team_id
                ),
                None,
            )
            opponent_name = (
                opponent.team.description
                if opponent is not None and opponent.team_id
                else "—"
            )
            opponent_url = (
                reverse(
                    ROSTER_TEAM_GAMEDAYS_FOR_SEASON,
                    kwargs={"pk": opponent.team_id, "season_id": season.pk},
                )
                if opponent is not None and opponent.team_id
                else ""
            )
            opponent_score = _score(opponent) if opponent is not None else (row.pa or 0)
            own_score = _score(row)
            own_first = row.isHome
            home_score = own_score if own_first else opponent_score
            away_score = opponent_score if own_first else own_score
            if own_score > opponent_score:
                outcome = "win"
            elif own_score < opponent_score:
                outcome = "loss"
            else:
                outcome = "draw"
            groups.setdefault(gameday.league.name, []).append(
                {
                    "date": gameday.date,
                    "gameday_name": gameday.name,
                    "gameday_id": gameday.pk,
                    "gameday_url": reverse(
                        LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk}
                    ),
                    "opponent": opponent_name,
                    "opponent_id": (opponent.team_id if opponent is not None else None),
                    "opponent_url": opponent_url,
                    "home_score": home_score,
                    "away_score": away_score,
                    "own_score": own_score,
                    "opponent_score": opponent_score,
                    "outcome": outcome,
                    "is_home": row.isHome,
                    "scheduled": game.scheduled,
                }
            )
        return [{"league_name": name, "games": games} for name, games in groups.items()]

    def get(self, request, *args, **kwargs):
        team = self._team()
        seasons, selected = self._seasons_and_selected(team)
        calendar_url = liveticker_hooks.team_calendar_url(team.pk)
        return render(
            request,
            self.template_name,
            {
                "team": team,
                "team_id": team.pk,
                "season": selected,
                "seasons": seasons,
                "league_groups": self._league_groups(team, selected),
                "roster_url": team_dashboard_url(
                    team, selected.pk if selected is not None else None
                ),
                "calendar_url": calendar_url,
                "webcal_url": re.sub(r"^https?:", "webcal:", calendar_url),
            },
        )


__all__ = [
    "ROSTER_TEAM_GAMEDAYS",
    "ROSTER_TEAM_GAMEDAYS_FOR_SEASON",
    "TeamGamedaysView",
]
