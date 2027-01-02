"""Public association dashboard at ``/association/<slug>/`` (#3566)."""

from dataclasses import dataclass
from typing import Optional

from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_safe

from core.authz import can
from core.authz.views import actor_for
from core.serializer_utils import Obfuscator
from gamedays.constants import (
    LEAGUE_GAMEDAY_DETAIL,
    LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
)
from gamedays.models import (
    Association,
    Gameday,
    Gameinfo,
    Gameresult,
    League,
    Season,
    SeasonLeagueTeam,
    Team,
)
from gamedays.service.association_metrics import (
    association_gamedays,
    child_associations,
    last_completed_gameday,
    owned_leagues,
    representative_teams,
    upcoming_gamedays,
)
from gamedays.service.club_metrics import ADULTS, UNKNOWN, WOMEN, YOUTH, category_bucket
from gamedays.service.fan_display import team_display_label
from gamedays.service.team_repository_service import build_club_directory
from gamedays.service.team_urls import team_dashboard_url
from officials.service.association_officials_metrics import (
    association_license_breakdown,
    association_officials_queryset,
)
from officials.service.official_service import LICENSE_LEVELS
from roster.service.association_roster_metrics import association_category_counts


@dataclass(frozen=True)
class LeagueCard:
    league: League
    team_count: int
    gameday_count: int
    next_gameday: Optional[Gameday]
    url: str = ""


@dataclass(frozen=True)
class GamedayCard:
    gameday: Gameday
    league_name: str
    url: str
    games: tuple = ()


@dataclass(frozen=True)
class OfficialRow:
    display_name: str
    team_name: str
    revealed: bool


def _season_year(season: Optional[Season]) -> int:
    slug = (getattr(season, "slug", "") or "").strip()
    if len(slug) >= 4 and slug[-4:].isdigit():
        return int(slug[-4:])
    return timezone.localdate().year


def _current_season(association) -> Optional[Season]:
    return (
        Season.objects.filter(seasonleagueteam__league__association=association)
        .distinct()
        .order_by("-slug")
        .first()
        or Season.objects.filter(gameday__league__association=association)
        .distinct()
        .order_by("-slug")
        .first()
    )


def _league_cards(association, season, today=None) -> list[LeagueCard]:
    leagues = list(owned_leagues(association))
    if not leagues:
        return []
    today = today or timezone.localdate()
    team_counts = {}
    gameday_counts = {}
    if season is not None:
        team_counts = dict(
            SeasonLeagueTeam.objects.filter(season=season, league__in=leagues)
            .annotate(team_count=Count("teams", distinct=True))
            .values_list("league_id", "team_count")
        )
        gameday_counts = dict(
            Gameday.objects.filter(season=season, league__in=leagues)
            .exclude(status=Gameday.STATUS_DRAFT)
            .values_list("league_id")
            .annotate(count=Count("pk"))
        )
    next_by_league = {}
    for gameday in (
        Gameday.objects.filter(league__in=leagues, date__gte=today)
        .exclude(status=Gameday.STATUS_DRAFT)
        .order_by("date", "start", "pk")
    ):
        next_by_league.setdefault(gameday.league_id, gameday)
    cards = []
    for league in leagues:
        url = ""
        if season is not None:
            url = reverse(
                LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
                kwargs={"season": season.pk, "league": league.slug},
            )
        cards.append(
            LeagueCard(
                league=league,
                team_count=team_counts.get(league.pk, 0),
                gameday_count=gameday_counts.get(league.pk, 0),
                next_gameday=next_by_league.get(league.pk),
                url=url,
            )
        )
    return cards


def _child_cards(association):
    return list(
        child_associations(association).annotate(
            league_count=Count("leagues", distinct=True),
            club_count=Count("club", distinct=True),
            team_count=Count("team", distinct=True),
        )
    )


def _member_club_cards(association):
    cards = []
    for card in build_club_directory():
        if card.club.association_id != association.pk:
            continue
        cards.append(
            {
                "club": card.club,
                "teams": [
                    {
                        "team": entry.team,
                        "display_name": entry.display_name,
                        "leagues": entry.leagues,
                    }
                    for entry in card.teams
                ],
            }
        )
    return cards


def _representative_team_cards(association):
    return [
        {
            "team": team,
            "display_name": team_display_label(team),
            "club_name": team.club.name if team.club_id else "",
        }
        for team in representative_teams(association).select_related("club")
    ]


def _category_rows(association, season, officials) -> list[dict]:
    counts = association_category_counts(association, season)
    team_category = {
        team.pk: category_bucket(team.category)
        for team in Team.objects.filter(
            Q(club__association=association) | Q(association=association)
        ).only("pk", "category")
    }
    officials_per_bucket = {}
    for official in officials:
        bucket = team_category.get(official.team_id, UNKNOWN)
        officials_per_bucket[bucket] = officials_per_bucket.get(bucket, 0) + 1

    def row(key, label):
        values = counts.get(key, {"teams": 0, "players": 0, "sideline": 0})
        return {
            "key": key,
            "label": label,
            "teams": values["teams"],
            "players": values["players"],
            "sideline": values["sideline"],
            "officials": officials_per_bucket.get(key, 0),
        }

    rows = [
        row(ADULTS, _("teammanager.club_detail.category_adults")),
        row(WOMEN, _("teammanager.club_detail.category_women")),
        row(YOUTH, _("teammanager.club_detail.category_youth")),
    ]
    unknown = row(UNKNOWN, _("teammanager.club_detail.category_unknown"))
    if any(unknown[key] for key in ("teams", "players", "sideline", "officials")):
        rows.append(unknown)
    return rows


def _legacy_reveal(request, association) -> bool:
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    return bool(user.is_staff or user.username == association.abbr)


def _can_reveal_officials(request, association) -> bool:
    if request is None:
        return False
    if _legacy_reveal(request, association):
        return True
    if not getattr(getattr(request, "user", None), "is_authenticated", False):
        return False
    actor = actor_for(request)[0]
    return bool(can(actor, "officials.read_unmasked", association))


def _can_manage_association(request, association) -> bool:
    """Edit/history buttons: association.manage holders (plus legacy staff)."""
    if request is None:
        return False
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if user.is_staff:
        return True
    actor = actor_for(request)[0]
    return bool(can(actor, "association.manage", association))


def _official_display_name(official, revealed: bool) -> str:
    if revealed:
        return f"{official.last_name}, {official.first_name}"
    return (
        f"{Obfuscator.obfuscate(official.last_name)}, "
        f"{Obfuscator.obfuscate(official.first_name)}"
    )


def _officials_context(association, season, request):
    year = _season_year(season)
    officials = list(association_officials_queryset(association, year))
    breakdown = association_license_breakdown(association, year)
    reveal = _can_reveal_officials(request, association)
    rows = [
        OfficialRow(
            display_name=_official_display_name(official, reveal),
            team_name=official.team.description if official.team_id else "",
            revealed=reveal,
        )
        for official in officials
    ]
    license_cards = [
        {
            "key": "total",
            "label": _("teammanager.association_detail.license_total"),
            "count": breakdown["total"],
        }
    ]
    license_cards.extend(
        {"key": level, "label": level, "count": breakdown[level]}
        for level in LICENSE_LEVELS
    )
    license_cards.append(
        {
            "key": "no_license",
            "label": _("teammanager.association_detail.license_none"),
            "count": breakdown["no_license"],
        }
    )
    return officials, rows, license_cards, reveal


def _gameday_card(gameday, leagues_by_id, games=()) -> GamedayCard:
    league = leagues_by_id.get(gameday.league_id)
    return GamedayCard(
        gameday=gameday,
        league_name=league.name if league is not None else "",
        url=reverse(LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk}),
        games=games,
    )


def _last_games(gameday) -> tuple:
    games = []
    for game in (
        Gameinfo.objects.filter(gameday=gameday)
        .prefetch_related(
            Prefetch(
                "gameresult_set",
                queryset=Gameresult.objects.select_related("team").order_by(
                    "-isHome", "pk"
                ),
            )
        )
        .order_by("scheduled", "field", "pk")
    ):
        results = list(game.gameresult_set.all())
        home = next((row for row in results if row.isHome), None)
        away = next((row for row in results if not row.isHome), None)

        def team_name(result):
            if result is None or result.team is None:
                return "—"
            return team_display_label(result.team)

        def score(result):
            if result is None:
                return 0
            return (result.fh or 0) + (result.sh or 0)

        games.append(
            {
                "home_name": team_name(home),
                "away_name": team_name(away),
                "home_score": score(home),
                "away_score": score(away),
            }
        )
    return tuple(games)


def _gameday_cards(association) -> tuple:
    upcoming = list(upcoming_gamedays(association, limit=3))
    last = last_completed_gameday(association)
    league_ids = {g.league_id for g in upcoming if g.league_id}
    if last is not None and last.league_id:
        league_ids.add(last.league_id)
    leagues_by_id = League.objects.in_bulk(league_ids) if league_ids else {}
    upcoming_cards = [_gameday_card(g, leagues_by_id) for g in upcoming]
    last_card = (
        _gameday_card(last, leagues_by_id, _last_games(last))
        if last is not None
        else None
    )
    return upcoming_cards, last_card


def association_detail_context(association: Association, request=None) -> dict:
    season = _current_season(association)
    today = timezone.localdate()
    raw_officials, officials, license_cards, can_view_officials = _officials_context(
        association, season, request
    )
    club_cards = _member_club_cards(association)
    category_rows = _category_rows(association, season, raw_officials)
    upcoming_cards, last_card = _gameday_cards(association)
    gameday_count = association_gamedays(association).count()
    can_manage = _can_manage_association(request, association)
    return {
        "association": association,
        "season": season,
        "can_edit_association": can_manage,
        "can_view_history": can_manage,
        "league_cards": _league_cards(association, season, today),
        "child_cards": _child_cards(association),
        "club_cards": club_cards,
        "representative_teams": _representative_team_cards(association),
        "category_rows": category_rows,
        "upcoming_gamedays": upcoming_cards,
        "last_gameday": last_card,
        "official_rows": officials,
        "license_cards": license_cards,
        "can_view_officials": can_view_officials,
        "metrics": {
            "clubs": len(club_cards),
            "officials": license_cards[0]["count"],
            "players": sum(row["players"] for row in category_rows),
            "gamedays": gameday_count,
        },
    }


@require_safe
def association_detail(request, slug):
    """Public association profile at ``/association/<slug>/`` (no drafts)."""
    association = get_object_or_404(
        Association.objects.select_related("parent").exclude(abbr="OHNE"),
        slug=slug,
    )
    return render(
        request,
        "association_detail.html",
        association_detail_context(association, request=request),
    )


association_detail.public_read = True
