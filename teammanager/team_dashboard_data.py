"""Read-model builders for the public team dashboard (#3370).

Every section returns plain data so the template never queries. The helpers
reuse the roster, officials, league-table and gamedays services instead of
re-deriving their rules, and keep the page query count flat.
"""

from __future__ import annotations

import logging

from django.urls import reverse
from django.utils import timezone

from core.serializer_utils import reveals_official_names
from gamedays.constants import LEAGUE_GAMEDAY_DETAIL
from gamedays.models import Gameday, Gameresult, Gameinfo
from gamedays.permissions import authz_actor
from gamedays.service.builders import TableContextBuilder
from gamedays.service.fan_display import team_display_label
from gamedays.service.team_urls import team_dashboard_url
from league_table.constants import LEAGUE_TABLE_OVERALL_TABLE_BY_SLUG_AND_LEAGUE
from league_table.service.league_table_service import LeagueTableService
from officials.identity import acting_official_id
from officials.models import Official
from officials.selfservice.policy import is_officials_staff
from officials.service.game_official_licenses import resolve_current_licenses
from officials.service.official_service import OfficialService
from officials.service.officiated_games import team_officiated_games
from roster.constants import ROSTER_TEAM_GAMEDAYS, ROSTER_TEAM_GAMEDAYS_FOR_SEASON

logger = logging.getLogger(__name__)


def season_year(season) -> int:
    """The calendar year the officials page scope uses for a season."""
    slug = (getattr(season, "slug", "") or "").strip()
    if len(slug) >= 4 and slug[-4:].isdigit():
        return int(slug[-4:])
    return timezone.localdate().year


def _score(result) -> int:
    return (result.fh or 0) + (result.sh or 0)


def _outcome(own_score: int, opponent_score: int) -> str:
    if own_score > opponent_score:
        return "win"
    if own_score < opponent_score:
        return "loss"
    return "draw"


def _game_entry(row, opponent, season, team) -> dict:
    game = row.gameinfo
    gameday = game.gameday
    own_score = _score(row)
    opponent_score = _score(opponent) if opponent is not None else (row.pa or 0)
    opponent_team = getattr(opponent, "team", None) if opponent is not None else None
    opponent_url = (
        team_dashboard_url(opponent_team, season.pk if season else None)
        if opponent_team is not None and opponent_team.club_id
        else ""
    )
    return {
        "date": gameday.date,
        "scheduled": game.scheduled,
        "field": game.field,
        "status": game.status,
        "gameday_id": gameday.pk,
        "gameday_name": gameday.name,
        "gameday_url": reverse(LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk}),
        "league_name": gameday.league.name,
        "address": gameday.address or "",
        "opponent": (
            team_display_label(opponent_team) if opponent_team is not None else "—"
        ),
        "opponent_id": getattr(opponent_team, "pk", None),
        "opponent_url": opponent_url,
        "is_home": row.isHome,
        "own_score": own_score,
        "opponent_score": opponent_score,
        "outcome": _outcome(own_score, opponent_score),
    }


def build_gameday_context(team, season, today=None) -> dict:
    """Upcoming games and the last played gameday of one team in a season."""
    empty = {
        "upcoming": [],
        "last": None,
        "past_count": 0,
        "gameday_count": 0,
        "games_played": 0,
        "all_url": reverse(ROSTER_TEAM_GAMEDAYS, kwargs={"pk": team.pk}),
    }
    if season is None:
        return empty
    today = today or timezone.localdate()
    rows = list(
        Gameresult.objects.filter(team=team, gameinfo__gameday__season=season)
        .exclude(gameinfo__gameday__status=Gameday.STATUS_DRAFT)
        .select_related("team", "gameinfo__gameday__league", "gameinfo")
        .order_by(
            "gameinfo__gameday__date",
            "gameinfo__scheduled",
            "gameinfo__field",
            "gameinfo__pk",
            "pk",
        )
    )
    if not rows:
        empty["all_url"] = reverse(
            ROSTER_TEAM_GAMEDAYS_FOR_SEASON,
            kwargs={"pk": team.pk, "season_id": season.pk},
        )
        return empty
    game_ids = {row.gameinfo_id for row in rows}
    others = {}
    for other in Gameresult.objects.filter(gameinfo_id__in=game_ids).select_related(
        "team__club"
    ):
        others.setdefault(other.gameinfo_id, []).append(other)
    upcoming = []
    past = []
    for row in rows:
        game = row.gameinfo
        gameday = game.gameday
        opponent = next(
            (
                other
                for other in others.get(game.pk, [])
                if other.isHome != row.isHome and other.team_id != row.team_id
            ),
            None,
        )
        entry = _game_entry(row, opponent, season, team)
        is_upcoming = gameday.date > today or (
            gameday.date == today and game.status != Gameinfo.STATUS_COMPLETED
        )
        if is_upcoming:
            upcoming.append(entry)
        else:
            past.append(entry)
    last = None
    if past:
        latest = max(past, key=lambda item: (item["date"], item["gameday_id"]))
        latest_games = [
            item for item in past if item["gameday_id"] == latest["gameday_id"]
        ]
        last = dict(latest)
        last["games"] = latest_games
    return {
        "upcoming": upcoming,
        "last": last,
        "past_count": len({item["gameday_id"] for item in past}),
        "gameday_count": len({row.gameinfo.gameday_id for row in rows}),
        "games_played": sum(
            1 for row in rows if row.gameinfo.status == Gameinfo.STATUS_COMPLETED
        ),
        "all_url": reverse(
            ROSTER_TEAM_GAMEDAYS_FOR_SEASON,
            kwargs={"pk": team.pk, "season_id": season.pk},
        ),
    }


def build_club_gameday_context(
    teams, season, club=None, today=None, upcoming_limit=3
) -> dict:
    """Upcoming games (max ``upcoming_limit``) and one team's last gameday.

    The latest gameday of the season's results wins; when several teams played
    it, the first team row returned by the database query is shown.
    """
    team_ids = [team.pk for team in teams]
    all_url = (
        reverse("club-season-games", kwargs={"slug": club.slug})
        if club is not None
        else ""
    )
    empty = {
        "upcoming": [],
        "last": None,
        "past_count": 0,
        "gameday_count": 0,
        "games_played": 0,
        "all_url": all_url,
    }
    if season is None or not team_ids:
        return empty
    today = today or timezone.localdate()
    rows = list(
        Gameresult.objects.filter(
            team_id__in=team_ids, gameinfo__gameday__season=season
        )
        .exclude(gameinfo__gameday__status=Gameday.STATUS_DRAFT)
        .select_related("team", "gameinfo__gameday__league", "gameinfo")
        .order_by(
            "gameinfo__gameday__date",
            "gameinfo__scheduled",
            "gameinfo__field",
            "gameinfo__pk",
            "pk",
        )
    )
    if not rows:
        return empty
    game_ids = {row.gameinfo_id for row in rows}
    others = {}
    for other in Gameresult.objects.filter(gameinfo_id__in=game_ids).select_related(
        "team__club"
    ):
        others.setdefault(other.gameinfo_id, []).append(other)
    upcoming = []
    past = []
    for row in rows:
        game = row.gameinfo
        gameday = game.gameday
        opponent = next(
            (
                other
                for other in others.get(game.pk, [])
                if other.isHome != row.isHome and other.team_id != row.team_id
            ),
            None,
        )
        entry = _game_entry(row, opponent, season, row.team)
        entry["team_id"] = row.team_id
        entry["team_name"] = team_display_label(row.team)
        is_upcoming = gameday.date > today or (
            gameday.date == today and game.status != Gameinfo.STATUS_COMPLETED
        )
        (upcoming if is_upcoming else past).append(entry)
    last = None
    if past:
        latest = max(past, key=lambda item: (item["date"], item["gameday_id"]))
        last = dict(latest)
        last["games"] = [
            item
            for item in past
            if item["gameday_id"] == latest["gameday_id"]
            and item["team_id"] == latest["team_id"]
        ]
    return {
        "upcoming": upcoming[:upcoming_limit],
        "last": last,
        "past_count": len({item["gameday_id"] for item in past}),
        "gameday_count": len({row.gameinfo.gameday_id for row in rows}),
        "games_played": sum(
            1 for row in rows if row.gameinfo.status == Gameinfo.STATUS_COMPLETED
        ),
        "all_url": all_url,
    }


def build_standings(team, memberships) -> list[dict]:
    """Compact standings per league the team is registered in for the season."""
    tables = []
    for membership in memberships:
        league = membership.league
        try:
            table = LeagueTableService.from_league_and_season(
                league.slug, membership.season.slug
            ).get_standing()
            built = TableContextBuilder.build(table)
        except Exception:
            logger.exception("team dashboard standings failed for %s", league.slug)
            continue
        rows = []
        for row in built.get("table") or []:
            if row.get("rank") is None:
                continue
            row = dict(row)
            team_id = row.get("team_id")
            try:
                row["is_own"] = team_id is not None and int(team_id) == team.pk
            except (TypeError, ValueError):
                row["is_own"] = False
            rows.append(row)
        if not rows:
            continue
        tables.append(
            {
                "league": league,
                "league_name": league.name,
                "url": reverse(
                    LEAGUE_TABLE_OVERALL_TABLE_BY_SLUG_AND_LEAGUE,
                    kwargs={
                        "league": league.slug,
                        "season": membership.season.slug,
                    },
                ),
                "rows": rows,
            }
        )
    return tables


def build_officials_context(team, request, year: int) -> dict:
    """The Officials tab: team officials table + officiated games + valid count."""
    user = request.user
    reveals = reveals_official_names(
        authz_actor(request),
        team,
        legacy=lambda: user.is_staff or getattr(team, "name", None) == user.username,
    )
    context = OfficialService().get_all_officials_with_team_infos(
        team.pk, year, reveals
    )
    official_ids = list(Official.objects.filter(team=team).values_list("pk", flat=True))
    licenses = resolve_current_licenses(official_ids) if official_ids else {}
    valid_count = sum(
        1
        for official_id in official_ids
        if licenses.get(official_id, {}).get("is_valid")
    )
    show_officiated = user.is_authenticated and acting_official_id(request) is None
    officiated = []
    if show_officiated:
        officiated = team_officiated_games(
            team.pk,
            year,
            include_official_actions=is_officials_staff(request),
            next_path=request.path,
        )
    return {
        "officials_list": context["officials_list"],
        "officials_season": year,
        "show_officiated_games": show_officiated,
        "officiated_games": officiated,
        "valid_officials": valid_count,
    }


def team_league_badges(memberships) -> list[dict]:
    return [
        {
            "name": membership.league.name,
            "url": reverse(
                LEAGUE_TABLE_OVERALL_TABLE_BY_SLUG_AND_LEAGUE,
                kwargs={
                    "league": membership.league.slug,
                    "season": membership.season.slug,
                },
            ),
        }
        for membership in memberships
    ]


def team_club_contact(club) -> dict:
    return {
        "homepage": club.homepage,
        "email": club.email,
        "facebook": club.facebook,
        "instagram": club.instagram,
        "youtube": club.youtube,
    }
