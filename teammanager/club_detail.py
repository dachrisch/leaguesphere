"""The public club detail page (#3241): profile, metrics and teams.

One ``Club`` is shown at ``/club/<slug>/``: its profile and addresses, the
numbers a visitor cares about (referees, teams, roster, gamedays at the venue,
games this season) and every team of the club linking into its roster.

The page is public and aggregates only: no player name, pass number or A/J
marker is rendered here, and the roster it links to keeps its own guest rule
(names and pass numbers obfuscated for anonymous visitors). The referee section
is rendered only for users allowed to read the club's official names.

Every count is computed, never stored, and the query count is flat: one query
per kind of data, however many teams or roster rows the club has.
"""

from dataclasses import dataclass, field
from datetime import date
from typing import Dict, Optional, Tuple
from urllib.parse import quote_plus

from django.db.models import Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_safe

from core.authz import Actor, can
from core.authz.views import actor_for
from core.serializer_utils import Obfuscator
from gamedays.models import (
    Club,
    Gameday,
    Gameinfo,
    Gameresult,
    Season,
    Team,
)
from gamedays.models.club import is_dummy_club
from gamedays.service.club_metrics import (
    ADULTS,
    UNKNOWN,
    WOMEN,
    YOUTH,
    category_bucket,
    club_team_queryset,
    season_aggregates,
    venue_gameday_q,
)
from gamedays.service.fan_display import team_display_label
from gamedays.service.team_urls import team_dashboard_url
from liveticker.constants import LIVETICKER_V2_GAME
from liveticker.service.liveticker_service import LIVE_STATUSES
from officials.service.club_referees import club_referees_queryset
from officials.service.game_official_licenses import resolve_current_licenses
from officials.service.name_masking import reveal_teams
from officials.service.official_profile import official_profile_gamelist_url
from officials.service.official_service import LICENSE_LEVELS
from roster.service.club_roster_metrics import (
    category_roster_counts,
    team_leagues,
    team_seasons,
)
from teammanager.club_history import can_view_club_history
from teammanager.team_dashboard_data import build_club_gameday_context


@dataclass(frozen=True)
class ClubTeam:
    """One team of the club plus the roster page it links to."""

    team: Team
    season_id: Optional[int]
    roster_url: str
    is_sg: bool = False
    member_clubs: tuple = ()
    display_name: str = ""
    leagues: tuple = ()
    leave_rename_url: str = ""


@dataclass(frozen=True)
class CategoryRow:
    """Teams, players, sideline personnel and officials of one category bucket."""

    key: str
    label: str
    teams: int
    players: int
    sideline: int
    officials: int = 0


@dataclass(frozen=True)
class LicenseStat:
    """One card of a team's referee breakdown."""

    key: str
    label: str
    count: int


@dataclass(frozen=True)
class ClubReferee:
    """One of the club's referees, with the name already masked or revealed."""

    official_id: int
    display_name: str
    moodle_linked: bool
    license: Optional[str] = None
    valid_until: Optional[object] = None
    is_valid: bool = False
    # Set only while the license has not started yet.
    starts_on: Optional[date] = None
    profile_url: str = ""
    sort_rank: int = 99
    license_key: str = "no_license"


@dataclass(frozen=True)
class RefereeGroup:
    """The club's referees assigned to one team, plus its license cards."""

    team: Team
    referees: list = field(default_factory=list)
    stats: list = field(default_factory=list)
    total: int = 0


@dataclass(frozen=True)
class LiveGameCard:
    """A compact live-score card shown above the club metrics."""

    gameday_id: int
    game_id: int
    gameday_name: str
    home_name: str
    away_name: str
    home_score: int
    away_score: int
    url: str


def _category_rows(
    teams_per_bucket: Dict[str, int],
    counts: Dict[str, Tuple[int, int]],
    officials_per_bucket: Optional[Dict[str, int]] = None,
) -> list[CategoryRow]:
    officials = officials_per_bucket or {}

    def row(key, label):
        players, sideline = counts.get(key, (0, 0))
        return CategoryRow(
            key=key,
            label=label,
            teams=teams_per_bucket.get(key, 0),
            players=players,
            sideline=sideline,
            officials=officials.get(key, 0),
        )

    rows = [
        row(ADULTS, _("teammanager.club_detail.category_adults")),
        row(WOMEN, _("teammanager.club_detail.category_women")),
        row(YOUTH, _("teammanager.club_detail.category_youth")),
    ]
    unknown = row(UNKNOWN, _("teammanager.club_detail.category_unknown"))
    if unknown.teams or unknown.players or unknown.sideline or unknown.officials:
        rows.append(unknown)
    return rows


def _address_lines(street, postal_code, city, country) -> list[str]:
    """The non-empty lines of an address: street, postal code + city, country."""
    lines = []
    if street:
        lines.append(street)
    city_line = " ".join(part for part in (postal_code, city) if part)
    if city_line:
        lines.append(city_line)
    if country:
        lines.append(country)
    return lines


def _venue_lines(club: Club) -> list[str]:
    lines = [club.venue_name] if club.venue_name else []
    return lines + _address_lines(
        club.venue_street,
        club.venue_postal_code,
        club.venue_city,
        club.venue_country,
    )


def _one_line_address(lines) -> str:
    return ", ".join(lines)


def _osm_url(line: str) -> str:
    return (
        f"https://www.openstreetmap.org/search?query={quote_plus(line)}" if line else ""
    )


def _hosted_gamedays(club: Club, season: Optional[Season] = None) -> int:
    """Gamedays at the club's venue, one query (no drafts; season-scoped if known)."""
    query = venue_gameday_q(club)
    if query is None:
        return 0
    gamedays = Gameday.objects.filter(query).exclude(status=Gameday.STATUS_DRAFT)
    if season is not None:
        gamedays = gamedays.filter(season=season)
    return gamedays.count()


def _games_played(team_ids, season: Optional[Season]) -> int:
    """Completed games of the club's teams in the club's season, one query."""
    return season_aggregates(team_ids, season)["games_played"]


def _sg_member_names(teams) -> Dict[int, tuple]:
    """SG team id -> member club names, one query, none without SG teams."""
    sg_ids = [team.pk for team in teams if team.is_sg]
    if not sg_ids:
        return {}
    names: Dict[int, list[str]] = {team_id: [] for team_id in sg_ids}
    for team_id, name in (
        Team.sg_clubs.through.objects.filter(team_id__in=sg_ids)
        .select_related("club")
        .order_by("club__name")
        .values_list("team_id", "club__name")
    ):
        names[team_id].append(name)
    return {team_id: tuple(values) for team_id, values in names.items()}


def _team_display_name(team) -> str:
    """The club-page team label: explicit display name, else description."""
    return team_display_label(team)


def _team_entries(
    teams,
    season_by_team: Dict[int, int],
    sg_member_names: Dict[int, tuple],
    leagues_by_team: Dict[int, tuple],
    can_rename: bool = False,
    club=None,
) -> list[ClubTeam]:
    entries = []
    for team in teams:
        season_id = season_by_team.get(team.pk)
        roster_url = team_dashboard_url(team, season_id, club=club)
        entries.append(
            ClubTeam(
                team=team,
                season_id=season_id,
                roster_url=roster_url,
                is_sg=team.is_sg,
                member_clubs=sg_member_names.get(team.pk, ()),
                display_name=_team_display_name(team),
                leagues=leagues_by_team.get(team.pk, ()),
                leave_rename_url=(
                    reverse("team-leave-rename-create", kwargs={"team_id": team.pk})
                    if can_rename
                    else ""
                ),
            )
        )
    return entries


def _profile_season_year(season: Optional[Season]) -> int:
    """The year used in official profile links (club season if it names one)."""
    slug = (getattr(season, "slug", "") or "").strip()
    if len(slug) >= 4 and slug[-4:].isdigit():
        return int(slug[-4:])
    return timezone.localdate().year


def _referee_display_name(revealed: bool, first_name: str, last_name: str) -> str:
    if revealed:
        return f"{last_name}, {first_name}"
    return f"{Obfuscator.obfuscate(last_name)}, {Obfuscator.obfuscate(first_name)}"


def _venue_map_card(club: Club) -> Optional[dict]:
    """OpenStreetMap embed centred on the club's venue coordinates."""
    if club.venue_latitude is None or club.venue_longitude is None:
        return None
    latitude = float(club.venue_latitude)
    longitude = float(club.venue_longitude)
    delta_latitude = 0.004
    delta_longitude = 0.006
    bbox = (
        f"{longitude - delta_longitude:.6f},{latitude - delta_latitude:.6f},"
        f"{longitude + delta_longitude:.6f},{latitude + delta_latitude:.6f}"
    )
    marker = f"{latitude:.6f},{longitude:.6f}"
    return {
        "embed_url": (
            "https://www.openstreetmap.org/export/embed.html"
            f"?bbox={bbox}&layer=mapnik&marker={marker}"
        ),
        "url": (
            "https://www.openstreetmap.org/"
            f"?mlat={latitude:.6f}&mlon={longitude:.6f}"
            f"#map=17/{latitude:.6f}/{longitude:.6f}"
        ),
        "latitude": latitude,
        "longitude": longitude,
    }


def _license_stats(referees) -> Tuple[int, list[LicenseStat]]:
    """Valid license counts above a team's official list."""
    counts = {level: 0 for level in LICENSE_LEVELS}
    no_license = 0
    for referee in referees:
        if referee.license not in counts:
            no_license += 1
        elif referee.is_valid:
            counts[referee.license] += 1
    total = sum(counts.values())
    stats = [
        LicenseStat("total", _("teammanager.club_detail.referee_stats_total"), total)
    ]
    stats.extend(LicenseStat(level, level, counts[level]) for level in LICENSE_LEVELS)
    stats.append(
        LicenseStat(
            "no_license",
            _("teammanager.club_detail.no_license"),
            no_license,
        )
    )
    return total, stats


def _club_referees(
    club, teams, request, season_year: int, can_manage_club: bool = False
) -> Tuple[list[RefereeGroup], int, bool, Dict[str, int]]:
    """The club's referees grouped by assigned team, with license details.

    Names follow ``officials.read_unmasked`` per team through
    ``officials.service.name_masking.reveal_teams``. The full section is only
    returned for actors allowed to read official names (staff, club managers,
    league admins, team managers / the team account); everyone else gets just
    the public aggregate count.
    """
    officials = list(
        club_referees_queryset(club)
        .select_related("team")
        .order_by("team__description", "last_name", "first_name", "pk")
    )
    team_buckets = {team.pk: category_bucket(team.category) for team in teams}
    officials_per_bucket: Dict[str, int] = {}
    for official in officials:
        bucket = team_buckets.get(official.team_id, UNKNOWN)
        officials_per_bucket[bucket] = officials_per_bucket.get(bucket, 0) + 1
    actor = actor_for(request)[0] if request is not None else Actor()
    user = getattr(request, "user", None)

    def legacy(team):
        return bool(
            user is not None
            and getattr(user, "is_authenticated", False)
            and (user.is_staff or team.name == user.username)
        )

    reveals = reveal_teams(actor, teams, legacy)
    authenticated = bool(user is not None and getattr(user, "is_authenticated", False))
    kernel_allowed = any(can(actor, "officials.read_unmasked", team) for team in teams)
    can_view_referees = authenticated and (
        bool(getattr(user, "is_staff", False))
        or can_manage_club
        or kernel_allowed
        or any(reveals.values())
    )
    licenses = (
        resolve_current_licenses([official.pk for official in officials])
        if officials
        else {}
    )
    valid_count = sum(
        1 for official in officials if licenses.get(official.pk, {}).get("is_valid")
    )
    if not can_view_referees:
        return [], valid_count, False, officials_per_bucket

    by_team: Dict[int, list[ClubReferee]] = {}
    for official in officials:
        license_info = licenses.get(
            official.pk,
            {"license": None, "valid_until": None, "is_valid": False},
        )
        valid_from = license_info.get("valid_from")
        license_name = license_info.get("license")
        rank = (
            LICENSE_LEVELS.index(license_name)
            if license_name in LICENSE_LEVELS
            else len(LICENSE_LEVELS)
        )
        by_team.setdefault(official.team_id, []).append(
            ClubReferee(
                official_id=official.pk,
                display_name=_referee_display_name(
                    reveals.get(official.team_id, False),
                    official.first_name,
                    official.last_name,
                ),
                moodle_linked=bool(official.external_id),
                license=license_name,
                valid_until=license_info.get("valid_until"),
                is_valid=bool(license_info.get("is_valid")),
                starts_on=(
                    valid_from if valid_from and valid_from > date.today() else None
                ),
                profile_url=official_profile_gamelist_url(official.pk, season_year),
                sort_rank=rank,
                license_key=(
                    license_name if license_name in LICENSE_LEVELS else "no_license"
                ),
            )
        )
    officials_by_id = {official.pk: official for official in officials}
    groups = []
    for team in teams:
        team_referees = by_team.get(team.pk, [])
        team_referees.sort(
            key=lambda referee: (
                referee.sort_rank,
                officials_by_id[referee.official_id].last_name.casefold(),
                officials_by_id[referee.official_id].first_name.casefold(),
                referee.official_id,
            )
        )
        total, stats = _license_stats(team_referees)
        groups.append(
            RefereeGroup(team=team, referees=team_referees, stats=stats, total=total)
        )
    return groups, valid_count, True, officials_per_bucket


def _live_game_cards(team_ids) -> list[LiveGameCard]:
    """Compact score cards for live games of the club's teams (one query pair)."""
    if not team_ids:
        return []
    games = list(
        Gameinfo.objects.filter(
            status__in=LIVE_STATUSES,
            gameresult__team_id__in=team_ids,
            gameday__date=timezone.localdate(),
        )
        .exclude(gameday__status=Gameday.STATUS_DRAFT)
        .distinct()
        .select_related("gameday")
        .prefetch_related(
            Prefetch(
                "gameresult_set",
                queryset=Gameresult.objects.select_related("team").order_by(
                    "-isHome", "pk"
                ),
            )
        )
        .order_by("gameday__date", "scheduled", "field", "pk")
    )
    if not games:
        return []

    cards = []
    for game in games:
        results = list(game.gameresult_set.all())
        home = next((row for row in results if row.isHome), None)
        away = next((row for row in results if not row.isHome), None)
        home_team = home.team if home and home.team_id else None
        away_team = away.team if away and away.team_id else None

        def score_of(result) -> int:
            if result is None:
                return 0
            return (result.fh or 0) + (result.sh or 0)

        cards.append(
            LiveGameCard(
                gameday_id=game.gameday_id,
                game_id=game.pk,
                gameday_name=game.gameday.name,
                home_name=_team_display_name(home_team) if home_team else "—",
                away_name=_team_display_name(away_team) if away_team else "—",
                home_score=score_of(home),
                away_score=score_of(away),
                url=reverse(
                    LIVETICKER_V2_GAME,
                    kwargs={"gameday_id": game.gameday_id, "game_id": game.pk},
                ),
            )
        )
    return cards


def club_detail_context(
    club: Club, can_view_history: bool = False, request=None
) -> dict:
    """Everything the club page renders, with a flat number of queries."""
    teams = list(club_team_queryset(club))
    team_ids = [team.pk for team in teams]
    sg_member_names = _sg_member_names(teams)
    season_by_team, club_season_id = team_seasons(team_ids)
    leagues_by_team = team_leagues(team_ids, season_by_team)
    club_season = (
        Season.objects.filter(pk=club_season_id).first() if club_season_id else None
    )
    counts = category_roster_counts(team_ids, club_season)
    teams_per_bucket: Dict[str, int] = {}
    for team in teams:
        key = category_bucket(team.category)
        teams_per_bucket[key] = teams_per_bucket.get(key, 0) + 1
    season_year = _profile_season_year(club_season)
    referee_groups, referee_count, can_view_referees, officials_per_bucket = (
        _club_referees(
            club, teams, request, season_year, can_manage_club=can_view_history
        )
    )
    category_rows = _category_rows(teams_per_bucket, counts, officials_per_bucket)
    club_address = _one_line_address(
        _address_lines(club.street, club.postal_code, club.city, club.country)
    )
    venue_address = _one_line_address(_venue_lines(club))
    return {
        "club": club,
        "can_view_history": can_view_history,
        "can_edit_club": can_view_history,
        "can_reassign_referees": can_view_history,
        "can_view_referees": can_view_referees,
        "club_address_lines": _address_lines(
            club.street, club.postal_code, club.city, club.country
        ),
        "venue_address_lines": _venue_lines(club),
        "club_address": club_address,
        "club_address_osm_url": _osm_url(club_address),
        "venue_address": venue_address,
        "venue_address_osm_url": _osm_url(venue_address),
        "venue_map": _venue_map_card(club),
        "club_season": club_season,
        "gamedays": build_club_gameday_context(teams, club_season, club=club),
        "team_entries": _team_entries(
            teams,
            season_by_team,
            sg_member_names,
            leagues_by_team,
            can_rename=can_view_history,
            club=club,
        ),
        "destination_teams": teams,
        "category_rows": category_rows,
        "referee_groups": referee_groups,
        "live_games": _live_game_cards(team_ids),
        "metrics": {
            "referees": referee_count,
            "players": sum(row.players for row in category_rows),
            "gamedays_hosted": _hosted_gamedays(club, club_season),
            "games_played": _games_played(team_ids, club_season),
        },
    }


@require_safe
def clubdetail(request, slug):
    """Public club profile at ``/club/<slug>/`` (#3241).

    Public read of the club's published profile and gameday-derived data: the
    page shows aggregates only (no player names, pass numbers or A/J markers),
    so every visitor may read it. The full referee section is added only when
    the viewer is allowed to read official names. No catalogue action fits a
    club profile yet (the edit UI follow-up adds the club scope), so the view
    declares itself a public read instead: safe methods only, no rollout
    switch involved.
    """
    club = get_object_or_404(Club.objects.select_related("association"), slug=slug)
    if is_dummy_club(club):
        raise Http404("club not found")
    return render(
        request,
        "club_detail.html",
        club_detail_context(
            club,
            can_view_history=can_view_club_history(request, club),
            request=request,
        ),
    )


clubdetail.public_read = True
