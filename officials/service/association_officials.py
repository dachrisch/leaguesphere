"""Association officials list v2: union rows, scoping and grouping (#3569)."""

from django.db.models import Q
from django.utils.translation import gettext as _

from core.authz import Actor, can, scopes_for
from gamedays.models import Association, SeasonLeagueTeam
from gamedays.permissions import authz_actor
from officials.service.association_officials_metrics import (
    association_officials_queryset,
)

SCOPE_ACTIONS = ("officials.manage", "officials.read_unmasked")
GROUP_OPTIONS = ("league", "club", "flat")
LICENSE_FILTERS = ("valid", "all", "unlicensed")


def association_legacy_check(user, abbr: str) -> bool:
    """Staff, or the association's own shared account."""
    return bool(
        getattr(user, "is_staff", False) or getattr(user, "username", None) == abbr
    )


def association_reveal_flags(request, association: Association) -> tuple[bool, bool]:
    """``(reveals_names, reveals_contact)`` for one association list.

    The legacy rule (staff, the association's shared account) keeps today's
    access. A signed-in user otherwise needs ``officials.manage`` on that
    association for contact data (e-mails, courses, CSV) and either manage or
    ``officials.read_unmasked`` for names. Another association's grant never
    matches: the association is the object handed to the kernel.
    """
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return False, False
    if association_legacy_check(user, association.abbr):
        return True, True
    actor = authz_actor(request)
    if can(actor, "officials.manage", association):
        return True, True
    return bool(can(actor, "officials.read_unmasked", association)), False


def _league_team_ids(league_ids, year) -> frozenset:
    return frozenset(
        SeasonLeagueTeam.objects.filter(
            league_id__in=sorted(league_ids),
            season__slug__contains=str(year),
        )
        .values_list("teams__pk", flat=True)
        .distinct()
    )


def scoped_officials(
    association: Association,
    year,
    *,
    actor: Actor,
    license_filter: str = "valid",
):
    """The association's union queryset, narrowed for league-only actors.

    Platform and association reach see the whole association. A league admin
    with only league grants sees the officials of those leagues' teams in the
    year. Public visitors and actors without a relevant grant see the public
    rows (masked by the view).
    """
    officials = association_officials_queryset(
        association, year, license_filter=license_filter
    )
    if not actor.is_user:
        return officials
    association_ids = set()
    league_ids = set()
    for action in SCOPE_ACTIONS:
        scopes = scopes_for(actor, action)
        if scopes.platform:
            return officials
        association_ids.update(scopes.association_ids)
        league_ids.update(scopes.league_ids)
    if association.pk in association_ids:
        return officials
    if not league_ids:
        return officials
    team_ids = _league_team_ids(league_ids, year)
    return officials.filter(team_id__in=team_ids)


def _league_by_team(team_ids, year) -> dict:
    if not team_ids:
        return {}
    through = SeasonLeagueTeam.teams.through
    rows = (
        through.objects.filter(
            seasonleagueteam__season__slug__contains=str(year),
            team_id__in=sorted(team_ids),
        )
        .values_list(
            "team_id",
            "seasonleagueteam__league_id",
            "seasonleagueteam__league__name",
        )
        .order_by("seasonleagueteam__league__name", "seasonleagueteam__league_id")
    )
    leagues = {}
    for team_id, league_id, name in rows:
        leagues.setdefault(team_id, (league_id, name))
    return leagues


def _group_title_for_league(official, leagues) -> tuple[str, str]:
    league = leagues.get(official.team_id)
    if league is None:
        return "no-league", _("officials.association.group_no_league")
    league_id, name = league
    return f"league:{league_id}", name


def _group_title_for_club(official) -> tuple[str, str]:
    team = official.team
    if team is not None and team.club_id:
        return f"club:{team.club_id}", team.club.name
    if team is not None and team.description:
        return f"team:{team.pk}", team.description
    return "no-club", _("officials.association.group_no_club")


def build_official_groups(
    officials, rows, year, group_by: str = "league"
) -> list[dict]:
    """Group the serialized rows by league, by club, or into one flat group.

    Each official appears once; rows keep the queryset's order. League groups
    use the first current-season league of the official's team (sorted by name),
    and an official without one lands in the "no league" group.
    """
    if group_by == "flat":
        return [{"key": "flat", "title": "", "rows": list(rows)}]
    rows_by_id = {row["id"]: row for row in rows}
    groups = {}
    if group_by == "club":
        for official in officials:
            key, title = _group_title_for_club(official)
            group = groups.setdefault(
                key, {"key": key, "title": str(title), "rows": []}
            )
            group["rows"].append(rows_by_id[official.pk])
        return [
            groups[key]
            for key in sorted(groups, key=lambda k: (groups[k]["title"].casefold(), k))
        ]
    team_ids = {official.team_id for official in officials if official.team_id}
    leagues = _league_by_team(team_ids, year)
    for official in officials:
        key, title = _group_title_for_league(official, leagues)
        group = groups.setdefault(key, {"key": key, "title": str(title), "rows": []})
        group["rows"].append(rows_by_id[official.pk])
    return [
        groups[key]
        for key in sorted(groups, key=lambda k: (groups[k]["title"].casefold(), k))
    ]


def license_filter_of(value) -> str:
    """The requested licence filter, defaulting to the valid-only list."""
    return value if value in LICENSE_FILTERS else "valid"


def group_by_of(value) -> str:
    """The requested grouping, defaulting to league grouping."""
    return value if value in GROUP_OPTIONS else "league"
