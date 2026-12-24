"""Query-flat public venue map data (#3245).

One club has one venue. Markers are clubs with coordinates; clubs missing a
venue address or coordinates appear in the coverage list. Filters use
``SeasonLeagueTeam`` for league/season, the club's association and the same
category buckets as the club page. Only public aggregate data is built here;
no player data is read.
"""

from collections import defaultdict
from dataclasses import dataclass
from typing import Optional

from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext

from gamedays.models import (
    Association,
    Club,
    Gameday,
    League,
    Season,
    SeasonLeagueTeam,
    Team,
)
from gamedays.service.club_metrics import (
    ADULTS,
    WOMEN,
    YOUTH,
    category_bucket,
    safe_numeric_pk,
)
from gamedays.service.club_visibility import public_clubs, public_teams
from gamedays.service.fan_display import club_brand, resolve_fan_displays
from gamedays.service.venue import (
    venue_address_text,
    venue_has_address,
    venue_match_terms,
)

CATEGORY_KEYS = (ADULTS, WOMEN, YOUTH)
MISSING_VENUE = "missing_venue"
MISSING_COORDINATES = "missing_coordinates"


class InvalidVenueMapFilter(ValueError):
    """A query parameter value that cannot be a valid filter."""


@dataclass(frozen=True)
class VenueMapFilters:
    league: str = ""
    season: str = ""
    association: str = ""
    category: str = ""


@dataclass(frozen=True)
class ResolvedVenueMapFilters:
    league_id: Optional[int] = None
    season_id: Optional[int] = None
    association_id: Optional[int] = None
    category: str = ""
    no_match: bool = False

    @property
    def filters_teams(self) -> bool:
        return bool(self.league_id or self.season_id or self.category)


@dataclass(frozen=True)
class VenueMapState:
    leagues: tuple
    seasons: tuple
    associations: tuple
    clubs: tuple
    teams: tuple
    sg_memberships: tuple
    team_registrations: tuple
    gamedays: tuple


def parse_venue_map_query(raw_params) -> VenueMapFilters:
    """Read and validate the query parameters without touching the database."""
    category = str(raw_params.get("category") or "").strip()
    if category and category not in CATEGORY_KEYS:
        raise InvalidVenueMapFilter("category")
    return VenueMapFilters(
        league=str(raw_params.get("league") or "").strip(),
        season=str(raw_params.get("season") or "").strip(),
        association=str(raw_params.get("association") or "").strip(),
        category=category,
    )


def load_venue_map_state(today=None) -> VenueMapState:
    """Load everything the map needs in eight fixed queries.

    No prefetch_related on purpose: a prefetch is skipped when the queryset is
    empty, which would make the query count depend on the data size.
    """
    today = today or timezone.now().date()
    return VenueMapState(
        leagues=tuple(League.objects.order_by("name", "pk")),
        seasons=tuple(Season.objects.order_by("-name", "pk")),
        associations=tuple(Association.objects.order_by("name", "pk")),
        clubs=tuple(
            public_clubs(Club.objects.select_related("association")).order_by(
                "name", "pk"
            )
        ),
        teams=tuple(
            public_teams(Team.objects.select_related("club")).order_by(
                "description", "pk"
            )
        ),
        sg_memberships=tuple(
            Team.sg_clubs.through.objects.values_list("team_id", "club_id")
        ),
        team_registrations=tuple(
            SeasonLeagueTeam.teams.through.objects.values_list(
                "team_id",
                "seasonleagueteam__season_id",
                "seasonleagueteam__league_id",
            )
        ),
        gamedays=tuple(
            Gameday.objects.exclude(status=Gameday.STATUS_DRAFT)
            .filter(date__gte=today)
            .select_related("league", "season")
            .order_by("date", "start", "pk")
        ),
    )


def _resolve_option(options, raw: str, attr: str):
    """Return ``(pk, no_match)`` for an id-or-attr filter value."""
    if not raw:
        return None, False
    numeric = safe_numeric_pk(raw)
    if numeric is not None:
        for option in options:
            if option.pk == numeric:
                return option.pk, False
    for option in options:
        if getattr(option, attr) == raw:
            return option.pk, False
    return None, True


def resolve_venue_map_filters(
    state: VenueMapState, filters: VenueMapFilters
) -> ResolvedVenueMapFilters:
    league_id, league_missing = _resolve_option(state.leagues, filters.league, "slug")
    season_id, season_missing = _resolve_option(state.seasons, filters.season, "slug")
    association_id, association_missing = _resolve_option(
        state.associations, filters.association, "abbr"
    )
    return ResolvedVenueMapFilters(
        league_id=league_id,
        season_id=season_id,
        association_id=association_id,
        category=filters.category,
        no_match=league_missing or season_missing or association_missing,
    )


def venue_map_filter_options(state: VenueMapState) -> dict:
    """The select options rendered by the map page."""
    labels = {
        ADULTS: gettext("gamedays.venue_map.category_adults"),
        WOMEN: gettext("gamedays.venue_map.category_women"),
        YOUTH: gettext("gamedays.venue_map.category_youth"),
    }
    return {
        "leagues": [
            {"id": league.pk, "name": league.name, "slug": league.slug}
            for league in state.leagues
        ],
        "seasons": [
            {"id": season.pk, "name": season.name, "slug": season.slug}
            for season in state.seasons
        ],
        "associations": [
            {
                "id": association.pk,
                "abbr": association.abbr,
                "name": association.name,
            }
            for association in state.associations
        ],
        "categories": [{"key": key, "label": labels[key]} for key in CATEGORY_KEYS],
    }


def _club_payload(club) -> dict:
    return {
        "id": club.pk,
        "name": club.name,
        "display_name": club_brand(club),
        "slug": club.slug,
        "url": reverse("club-detail", kwargs={"slug": club.slug}),
    }


def _association_payload(association) -> Optional[dict]:
    if association is None:
        return None
    return {
        "id": association.pk,
        "abbr": association.abbr,
        "name": association.name,
    }


def _league_payload(league) -> dict:
    return {
        "id": league.pk,
        "name": league.name,
        "slug": league.slug,
    }


def _venue_payload(club) -> dict:
    return {
        "name": club.venue_name,
        "street": club.venue_street,
        "postal_code": club.venue_postal_code,
        "city": club.venue_city,
        "country": club.venue_country,
        "address": venue_address_text(club),
        "latitude": float(club.venue_latitude),
        "longitude": float(club.venue_longitude),
    }


def _gameday_payload(gameday) -> Optional[dict]:
    if gameday is None:
        return None
    return {
        "id": gameday.pk,
        "name": gameday.name,
        "date": gameday.date.isoformat(),
        "start": gameday.start.isoformat(),
        "league": gameday.league_id,
        "league_display": gameday.league.name,
        "season": gameday.season_id,
        "season_display": gameday.season.name,
        "url": reverse("league-gameday-detail", kwargs={"pk": gameday.pk}),
    }


def _team_payload(team, displays) -> dict:
    return {
        "id": team.pk,
        "name": team.name,
        "display_name": displays[team.pk].full_name,
        "category": team.category,
        "category_label": (str(team.get_category_display()) if team.category else ""),
    }


def _next_gamedays(state: VenueMapState, resolved: ResolvedVenueMapFilters):
    """The earliest matching future non-draft gameday per club."""
    next_by_club = {}
    club_terms = {
        club.pk: [term.casefold() for term in venue_match_terms(club)]
        for club in state.clubs
    }
    for gameday in state.gamedays:
        if resolved.league_id is not None and gameday.league_id != resolved.league_id:
            continue
        if resolved.season_id is not None and gameday.season_id != resolved.season_id:
            continue
        if gameday.venue_id:
            club_ids = (gameday.venue_id,)
        else:
            address = (gameday.address or "").casefold()
            if not address:
                continue
            club_ids = tuple(
                club_id
                for club_id, terms in club_terms.items()
                if any(term in address for term in terms)
            )
        for club_id in club_ids:
            next_by_club.setdefault(club_id, gameday)
    return next_by_club


def build_venue_map_payload(state: VenueMapState, filters: VenueMapFilters) -> dict:
    """Filter the loaded state into ``markers`` and ``coverage`` lists."""
    resolved = resolve_venue_map_filters(state, filters)
    if resolved.no_match:
        return {"markers": [], "coverage": []}

    team_clubs = defaultdict(set)
    for team in state.teams:
        if team.club_id:
            team_clubs[team.pk].add(team.club_id)
    for team_id, club_id in state.sg_memberships:
        team_clubs[team_id].add(club_id)

    club_teams = defaultdict(list)
    for team in state.teams:
        for club_id in team_clubs.get(team.pk, ()):
            club_teams[club_id].append(team)

    registrations = defaultdict(list)
    for team_id, season_id, league_id in state.team_registrations:
        registrations[team_id].append((season_id, league_id))

    def team_matches(team) -> bool:
        if resolved.league_id is not None or resolved.season_id is not None:
            pairs = registrations.get(team.pk, ())
            if not any(
                (resolved.league_id is None or league_id == resolved.league_id)
                and (resolved.season_id is None or season_id == resolved.season_id)
                for season_id, league_id in pairs
            ):
                return False
        if resolved.category and category_bucket(team.category) != resolved.category:
            return False
        return True

    displays = resolve_fan_displays(state.teams)
    next_by_club = _next_gamedays(state, resolved)
    league_by_id = {league.pk: league for league in state.leagues}
    season_rank = {season.pk: index for index, season in enumerate(state.seasons)}

    def club_leagues(club_teams):
        league_ranks = {}
        for team in club_teams:
            for season_id, league_id in registrations.get(team.pk, ()):
                if league_id not in league_by_id:
                    continue
                rank = season_rank.get(season_id, len(season_rank))
                if league_id not in league_ranks or rank < league_ranks[league_id]:
                    league_ranks[league_id] = rank
        ordered = sorted(
            league_ranks,
            key=lambda league_id: (
                league_ranks[league_id],
                league_by_id[league_id].name,
                league_id,
            ),
        )
        return [_league_payload(league_by_id[league_id]) for league_id in ordered]

    markers = []
    coverage = []
    for club in state.clubs:
        if (
            resolved.association_id is not None
            and club.association_id != resolved.association_id
        ):
            continue
        teams = club_teams.get(club.pk, [])
        if resolved.filters_teams:
            teams = [team for team in teams if team_matches(team)]
            if not teams:
                continue
        if club.venue_latitude is not None and club.venue_longitude is not None:
            markers.append(
                {
                    "club": _club_payload(club),
                    "association": _association_payload(club.association),
                    "venue": _venue_payload(club),
                    "teams": [_team_payload(team, displays) for team in teams],
                    "leagues": club_leagues(teams),
                    "next_gameday": _gameday_payload(next_by_club.get(club.pk)),
                }
            )
        else:
            coverage.append(
                {
                    "club": _club_payload(club),
                    "association": _association_payload(club.association),
                    "venue_address": venue_address_text(club),
                    "reason": (
                        MISSING_COORDINATES
                        if venue_has_address(club)
                        else MISSING_VENUE
                    ),
                }
            )
    return {"markers": markers, "coverage": coverage}
