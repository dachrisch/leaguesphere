from dataclasses import dataclass

from django.core.cache import cache

from gamedays.models import Club, SeasonLeagueTeam, Team
from gamedays.service.club_visibility import public_clubs, public_teams

ALL_TEAMS_CACHE_KEY = "all_teams"


@dataclass(frozen=True)
class ClubDirectoryTeam:
    team: Team
    display_name: str
    leagues: tuple = ()


@dataclass(frozen=True)
class ClubDirectoryCard:
    club: Club
    teams: tuple = ()
    search_text: str = ""


def _display_name(team) -> str:
    return (team.display_name or "").strip() or team.description


def _current_leagues(team_ids):
    """Map each team to the league names of its newest registered season."""
    if not team_ids:
        return {}
    rows = (
        SeasonLeagueTeam.objects.filter(teams__id__in=team_ids)
        .values_list("teams__id", "season_id", "season__slug", "league__name")
        .order_by("-season__slug", "season_id", "league__name")
    )
    newest = {}
    names = {}
    for team_id, season_id, season_slug, league_name in rows:
        current = newest.get(team_id)
        if current is None or season_slug > current[1]:
            newest[team_id] = (season_id, season_slug)
            names[team_id] = {league_name}
        elif season_slug == current[1] and season_id == current[0]:
            names[team_id].add(league_name)
    return {team_id: tuple(sorted(values)) for team_id, values in names.items()}


def build_club_directory():
    """Visible clubs with their visible teams (own teams + co-owned SGs)."""
    clubs = list(public_clubs(Club.objects.all()).order_by("name", "pk"))
    teams = list(
        public_teams(Team.objects.select_related("club")).order_by("description", "pk")
    )
    club_ids = {club.pk for club in clubs}
    club_teams = {club.pk: [] for club in clubs}
    own_teams = set()
    for team in teams:
        if team.club_id and team.club_id in club_ids:
            club_teams[team.club_id].append(team)
            own_teams.add(team.pk)
    sg_ids = [team.pk for team in teams if team.is_sg and team.pk not in own_teams]
    if sg_ids:
        team_by_id = {team.pk: team for team in teams}
        for team_id, club_id in Team.sg_clubs.through.objects.filter(
            team_id__in=sg_ids, club_id__in=club_ids
        ).values_list("team_id", "club_id"):
            club_teams[club_id].append(team_by_id[team_id])
    leagues = _current_leagues([team.pk for team in teams])
    cards = []
    for club in clubs:
        members = []
        for team in club_teams[club.pk]:
            members.append(
                ClubDirectoryTeam(
                    team=team,
                    display_name=_display_name(team),
                    leagues=leagues.get(team.pk, ()),
                )
            )
        members.sort(
            key=lambda member: (
                member.display_name.casefold(),
                member.team.pk,
            )
        )
        search_text = " ".join(
            part
            for part in [club.name, *(member.display_name for member in members)]
            if part
        ).casefold()
        cards.append(
            ClubDirectoryCard(
                club=club,
                teams=tuple(members),
                search_text=search_text,
            )
        )
    return cards


def get_club_directory():
    cached = cache.get(ALL_TEAMS_CACHE_KEY)
    if cached is not None:
        return cached
    cards = build_club_directory()
    cache.set(ALL_TEAMS_CACHE_KEY, cards, timeout=60 * 60 * 24)
    return cards


class TeamRepositoryService:
    def __init__(self, team_id):
        self.team = Team.objects.get(pk=team_id)

    def get_team_id(self):
        return self.team.pk

    def get_team_description(self):
        return self.team.description

    @staticmethod
    def get_club_directory():
        return get_club_directory()

    @staticmethod
    def get_all_teams():
        teams = {}
        for card in get_club_directory():
            for entry in card.teams:
                teams.setdefault(entry.team.pk, entry.team)
        return sorted(teams.values(), key=lambda team: (team.description, team.pk))
