"""The public club detail page (#3241): profile, metrics and teams.

One ``Club`` is shown at ``/club/<slug>/``: its profile and addresses, the
numbers a visitor cares about (referees, teams, roster, gamedays at the venue,
games this season) and every team of the club linking into its roster.

The page is public and aggregates only: no player name, pass number or A/J
marker is rendered here, and the roster it links to keeps its own guest rule
(names and pass numbers obfuscated for anonymous visitors).

Every count is computed, never stored, and the query count is flat: one query
per kind of data, however many teams or roster rows the club has.
"""

from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_safe

from core.authz import Actor
from core.authz.views import actor_for
from core.serializer_utils import Obfuscator
from gamedays.models import (
    Club,
    Gameday,
    Gameinfo,
    Gameresult,
    Season,
    SeasonLeagueTeam,
    Team,
    TeamCategory,
)
from officials.models import Official
from officials.service.name_masking import reveal_teams
from roster.constants import ROSTER_LIST, ROSTER_LIST_FOR_SEASON
from roster.models import Playerlist
from roster.service.roster_season_service import RosterSeasonService
from teammanager.club_history import can_view_club_history

ADULTS = "adults"
WOMEN = "women"
YOUTH = "youth"
UNKNOWN = "unknown"


@dataclass(frozen=True)
class ClubTeam:
    """One team of the club plus the roster page it links to."""

    team: Team
    season_id: Optional[int]
    roster_url: str
    is_sg: bool = False
    member_clubs: tuple = ()


@dataclass(frozen=True)
class CategoryRow:
    """Teams, players and sideline personnel of one category bucket."""

    key: str
    label: str
    teams: int
    players: int
    sideline: int


@dataclass(frozen=True)
class ClubReferee:
    """One of the club's referees, with the name already masked or revealed."""

    official_id: int
    display_name: str
    moodle_linked: bool


@dataclass(frozen=True)
class RefereeGroup:
    """The club's referees assigned to one team."""

    team: Team
    referees: list[ClubReferee]


def _bucket(category: str) -> str:
    """The page's category bucket: adults / women / youth / unknown.

    ``Team.category`` is an exact class (U11 … U19); the page groups every
    youth class together, like the issue's "adults / women / youth" wording.
    """
    if category == TeamCategory.WOMEN:
        return WOMEN
    if category == TeamCategory.ADULTS:
        return ADULTS
    if category:
        return YOUTH
    return UNKNOWN


def _team_seasons(team_ids) -> Tuple[Dict[int, int], Optional[int]]:
    """``(current season per team, newest season of the club)``, one query.

    ``Season`` has no dates: a team's current season is the newest ``slug``
    it holds a ``SeasonLeagueTeam`` row in, via
    ``RosterSeasonService.newest_seasons`` (the same rule as
    ``RosterSeasonService.current_season``). The club's season is the newest
    of those, used for the aggregated metrics.
    """
    if not team_ids:
        return {}, None
    newest = RosterSeasonService.newest_seasons(
        SeasonLeagueTeam.objects.filter(teams__id__in=team_ids).values_list(
            "teams__id", "season_id", "season__slug"
        )
    )
    season_by_team = {
        team_id: season_id for team_id, (season_id, _slug) in newest.items()
    }
    club_season_id = (
        max(newest.values(), key=lambda item: item[1])[0] if newest else None
    )
    return season_by_team, club_season_id


def _category_counts(team_ids, season) -> Dict[str, Tuple[int, int]]:
    """``bucket -> (players, sideline)`` of the season's roster, one query.

    The rows are the roster's own season scope (``RosterSeasonService``), so
    the numbers match what the roster page lists, not just the rows tagged
    with the season.
    """
    counts: Dict[str, Tuple[int, int]] = {}
    if season is None or not team_ids:
        return counts
    rows = (
        Playerlist.objects.filter(team_id__in=team_ids)
        .filter(RosterSeasonService.season_scope(season))
        .values("team__category")
        .annotate(
            players=Count("id", filter=Q(sideline_role__isnull=True)),
            sideline=Count("id", filter=Q(sideline_role__isnull=False)),
        )
    )
    for row in rows:
        key = _bucket(row["team__category"])
        players, sideline = counts.get(key, (0, 0))
        counts[key] = (players + row["players"], sideline + row["sideline"])
    return counts


def _category_rows(
    teams_per_bucket: Dict[str, int], counts: Dict[str, Tuple[int, int]]
) -> list[CategoryRow]:
    def row(key, label):
        players, sideline = counts.get(key, (0, 0))
        return CategoryRow(
            key=key,
            label=label,
            teams=teams_per_bucket.get(key, 0),
            players=players,
            sideline=sideline,
        )

    rows = [
        row(ADULTS, _("teammanager.club_detail.category_adults")),
        row(WOMEN, _("teammanager.club_detail.category_women")),
        row(YOUTH, _("teammanager.club_detail.category_youth")),
    ]
    unknown = row(UNKNOWN, _("teammanager.club_detail.category_unknown"))
    if unknown.teams or unknown.players or unknown.sideline:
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


def _hosted_gamedays(club: Club) -> int:
    """Gamedays at the club's venue, one query.

    ``Gameday.address`` is free text (there is no structured venue yet; the
    venue map is #3245), so a gameday counts as hosted when its address names
    the venue's street or its name. Drafts are not counted: the page is public
    and a draft is not. A club without a venue has none.
    """
    terms = [term for term in (club.venue_street, club.venue_name) if term]
    if not terms:
        return 0
    query = Q()
    for term in terms:
        query |= Q(address__icontains=term)
    return Gameday.objects.filter(query).exclude(status=Gameday.STATUS_DRAFT).count()


def _games_played(team_ids, season: Optional[Season]) -> int:
    """Completed games of the club's teams in the club's season, one query."""
    if season is None or not team_ids:
        return 0
    return (
        Gameresult.objects.filter(
            team_id__in=team_ids,
            gameinfo__gameday__season_id=season.pk,
            gameinfo__status=Gameinfo.STATUS_COMPLETED,
        )
        .values("gameinfo_id")
        .distinct()
        .count()
    )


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


def _team_entries(
    teams, season_by_team: Dict[int, int], sg_member_names: Dict[int, tuple]
) -> list[ClubTeam]:
    entries = []
    for team in teams:
        season_id = season_by_team.get(team.pk)
        if season_id is None:
            roster, kwargs = ROSTER_LIST, {"pk": team.pk}
        else:
            roster = ROSTER_LIST_FOR_SEASON
            kwargs = {"pk": team.pk, "season_id": season_id}
        entries.append(
            ClubTeam(
                team=team,
                season_id=season_id,
                roster_url=reverse(roster, kwargs=kwargs),
                is_sg=team.is_sg,
                member_clubs=sg_member_names.get(team.pk, ()),
            )
        )
    return entries


def _club_referees(club, teams, request) -> Tuple[list[RefereeGroup], int]:
    """The club's referees grouped by assigned team, one official query.

    Names follow ``officials.read_unmasked`` per team through
    ``officials.service.name_masking.reveal_teams``: anonymous visitors see
    masked names, staff (legacy while the area is off), a team manager on their
    team and a club manager on the club's teams see the unmasked names.
    """
    officials = list(
        Official.objects.filter(
            Q(team__club=club) | Q(team__is_sg=True, team__sg_clubs=club)
        )
        .distinct()
        .select_related("team")
        .order_by("team__description", "last_name", "first_name", "pk")
    )
    if not officials:
        return [], 0
    actor = actor_for(request)[0] if request is not None else Actor()
    user = getattr(request, "user", None)

    def legacy(team):
        return bool(
            user is not None
            and getattr(user, "is_authenticated", False)
            and (user.is_staff or team.name == user.username)
        )

    reveals = reveal_teams(actor, teams, legacy)
    by_team: Dict[int, list[ClubReferee]] = {}
    for official in officials:
        by_team.setdefault(official.team_id, []).append(
            ClubReferee(
                official_id=official.pk,
                display_name=Obfuscator.reveal_unless_obfuscated(
                    reveals.get(official.team_id, False),
                    official.first_name,
                    official.last_name,
                ),
                moodle_linked=bool(official.external_id),
            )
        )
    groups = [
        RefereeGroup(team=team, referees=by_team[team.pk])
        for team in teams
        if team.pk in by_team
    ]
    return groups, len(officials)


def club_detail_context(
    club: Club, can_view_history: bool = False, request=None
) -> dict:
    """Everything the club page renders, with a flat number of queries."""
    teams = list(
        Team.objects.filter(Q(club=club) | Q(is_sg=True, sg_clubs=club))
        .distinct()
        .order_by("description")
    )
    team_ids = [team.pk for team in teams]
    sg_member_names = _sg_member_names(teams)
    season_by_team, club_season_id = _team_seasons(team_ids)
    club_season = (
        Season.objects.filter(pk=club_season_id).first() if club_season_id else None
    )
    counts = _category_counts(team_ids, club_season)
    teams_per_bucket: Dict[str, int] = {}
    for team in teams:
        key = _bucket(team.category)
        teams_per_bucket[key] = teams_per_bucket.get(key, 0) + 1
    referee_groups, referee_count = _club_referees(club, teams, request)
    return {
        "club": club,
        "can_view_history": can_view_history,
        "can_edit_club": can_view_history,
        "can_reassign_referees": can_view_history,
        "club_address_lines": _address_lines(
            club.street, club.postal_code, club.city, club.country
        ),
        "venue_address_lines": _venue_lines(club),
        "club_season": club_season,
        "team_entries": _team_entries(teams, season_by_team, sg_member_names),
        "destination_teams": teams,
        "category_rows": _category_rows(teams_per_bucket, counts),
        "referee_groups": referee_groups,
        "metrics": {
            "referees": referee_count,
            "gamedays_hosted": _hosted_gamedays(club),
            "games_played": _games_played(team_ids, club_season),
        },
    }


@require_safe
def clubdetail(request, slug):
    """Public club profile at ``/club/<slug>/`` (#3241).

    Public read of the club's published profile and gameday-derived data: the
    page shows aggregates only (no player names, pass numbers or A/J markers),
    so every visitor may read it. No catalogue action fits a club profile yet
    (the edit UI follow-up adds the club scope), so the view declares itself a
    public read instead: safe methods only, no rollout switch involved.
    """
    club = get_object_or_404(Club.objects.select_related("association"), slug=slug)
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
