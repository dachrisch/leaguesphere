"""Club detail follow-up lists: venue gamedays and season games."""

from collections import OrderedDict

from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.http import require_safe

from gamedays.constants import LEAGUE_GAMEDAY_DETAIL
from gamedays.models import Club, Gameday, Gameresult, Season
from gamedays.service.club_metrics import club_team_queryset, venue_gameday_q
from gamedays.service.team_urls import team_dashboard_url
from roster.constants import ROSTER_TEAM_GAMEDAYS_FOR_SEASON
from roster.service.club_roster_metrics import team_seasons


def _club_with_season(slug):
    club = get_object_or_404(Club.objects.select_related("association"), slug=slug)
    teams = list(club_team_queryset(club))
    _season_by_team, season_id = team_seasons([team.pk for team in teams])
    season = Season.objects.filter(pk=season_id).first() if season_id else None
    return club, teams, season


def _score(result) -> int:
    return (result.fh or 0) + (result.sh or 0)


def _outcome(own_score, opponent_score) -> str:
    if own_score > opponent_score:
        return "win"
    if own_score < opponent_score:
        return "loss"
    return "draw"


@require_safe
def club_venue_gamedays(request, slug):
    """Public page: gamedays of the club season hosted at the club's venue."""
    club, teams, season = _club_with_season(slug)
    gamedays = []
    query = venue_gameday_q(club)
    if query is not None:
        gameday_qs = Gameday.objects.filter(query).exclude(status=Gameday.STATUS_DRAFT)
        if season is not None:
            gameday_qs = gameday_qs.filter(season=season)
        gamedays = list(
            gameday_qs.select_related("league", "season").order_by("-date", "name")
        )
    for gameday in gamedays:
        gameday.detail_url = reverse(LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk})
    return render(
        request,
        "club_venue_gamedays.html",
        {
            "club": club,
            "season": season,
            "destination_teams": teams,
            "gamedays": gamedays,
        },
    )


@require_safe
def club_season_games(request, slug):
    """Public page: all games of a season involving the club's teams, grouped by team."""
    club, teams, season = _club_with_season(slug)
    team_ids = [team.pk for team in teams]
    grouped = OrderedDict()
    if season is not None and team_ids:
        results = list(
            Gameresult.objects.filter(
                team_id__in=team_ids, gameinfo__gameday__season=season
            )
            .exclude(gameinfo__gameday__status=Gameday.STATUS_DRAFT)
            .select_related("team", "gameinfo__gameday__league")
            .order_by(
                "team__description",
                "gameinfo__gameday__date",
                "gameinfo__scheduled",
                "gameinfo__pk",
            )
        )
        game_ids = {row.gameinfo_id for row in results}
        by_game = {}
        if game_ids:
            for other in Gameresult.objects.filter(
                gameinfo_id__in=game_ids
            ).select_related("team"):
                by_game.setdefault(other.gameinfo_id, []).append(other)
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
            own_score = _score(row)
            opponent_score = _score(opponent) if opponent is not None else (row.pa or 0)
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
            grouped.setdefault(
                row.team_id,
                {
                    "team": row.team,
                    "team_url": team_dashboard_url(row.team, season.pk, club=club),
                    "games": [],
                },
            )["games"].append(
                {
                    "date": gameday.date,
                    "gameday_name": gameday.name,
                    "gameday_url": reverse(
                        LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk}
                    ),
                    "league_name": gameday.league.name,
                    "opponent": opponent_name,
                    "opponent_url": opponent_url,
                    "own_score": own_score,
                    "opponent_score": opponent_score,
                    "outcome": _outcome(own_score, opponent_score),
                }
            )
    return render(
        request,
        "club_season_games.html",
        {
            "club": club,
            "season": season,
            "destination_teams": teams,
            "team_games": list(grouped.values()),
        },
    )


club_venue_gamedays.public_read = True
club_season_games.public_read = True
