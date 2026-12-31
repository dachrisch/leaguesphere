"""League and team role management (R4-1; R40, R66, D17, D42).

What the role pages show and offer. The rule itself is the kernel's:
``Grant.objects.grant()``/``revoke()`` apply R66 (``access.policy.check_grant`` /
``check_revoke``) and write the ``RoleAudit`` row; this module asks the same
rule in advance, so a page offers nothing the write would refuse, and adds two
checks the pages need on top of it:

- **A team grant needs the team in its league's current season.** The kernel
  accepts a team in its current league (D32: the team's newest season). R66
  asks for SLT(league, current season) (D10): a team that played in league A
  last season and is not registered in A's current one is no longer A's to
  staff. ``team_leagues()`` gives the leagues in which the team is in the
  current season; a league admin may grant on the team only through one of
  those. A team manager of the team, or a ``SYSTEM_ADMIN``, needs one at all.
- **A shared account never gets ``people.manage`` (D42).** A team account
  (username = a team's name, or holding ``TEAM_ACCOUNT``) or an association
  account (username = an association's abbreviation) is refused any grant
  that carries ``people.manage``: anyone with the shared password could hand
  out roles. The seed refuses the same (``access.service.seed``).

Presets first, single actions as "advanced" (D17): ``options()``.
``SYSTEM_ADMIN`` and ``OFFICIALS_COORDINATOR`` are platform presets and never
fit a league or team scope; ``TEAM_ACCOUNT`` is offered to nobody: it marks a
seeded shared team account (D42) and is only shown and revoked here. Seeded
grants show where they came from: ``RoleAudit.source`` of their newest grant
row (R2-4).

Everything takes effect on the next request: the kernel loads grants once per
request (R40).
"""

from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, FrozenSet, List, Optional, Set, Tuple

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from access import actions as catalogue
from access import policy
from access.models import Grant, RoleAudit
from access.models.grant import derive_and_validate, shared_account_ids
from access.policy import DelegationError, check_grant, grants_for
from access.predicates import club_league_ids, current_leagues, team_club_ids
from core.authz import Actor
from gamedays.models import Club, League, SeasonLeagueTeam, Team
from gamedays.service.season import current_season, teams_for

# Presets a person can be given on these pages, in the order they are offered.
OFFERED_PRESETS = ("LEAGUE_ADMIN", "CLUB_MANAGER", "TEAM_MANAGER", "SCOREKEEPER")
# F5: the platform preset a SYSTEM_ADMIN may hand out on the platform page.
# SYSTEM_ADMIN itself is seed/console only (no last-admin guard in the kernel).
OFFERED_PLATFORM_PRESETS = ("OFFICIALS_COORDINATOR",)
PEOPLE = "people.manage"
NOT_ALLOWED = gettext_lazy("access.roles.not_allowed")


class RoleError(ValueError):
    """A grant or revoke the page cannot do; the message is for the user."""


@dataclass(frozen=True)
class Option:
    """One thing the grantor may grant: a preset or a single action."""

    key: str
    label: str
    preset: bool


@dataclass(frozen=True)
class GrantRow:
    """One grant in a scope, as the page lists it."""

    pk: int
    username: str
    full_name: str
    key: str
    label: str
    preset: bool
    team_account: bool
    source: str
    revocable: bool
    revoke_reason: str = ""
    # F5: where the grant lives (for the per-user page), who gave it and when
    scope_kind: str = ""
    scope_id: Optional[int] = None
    scope_name: str = ""
    scope_key: str = ""
    created_at: object = None
    granted_by: str = ""
    user_id: int = 0


@dataclass(frozen=True)
class PersonRow:
    """One person with grants in a league (F5 league persons section)."""

    pk: int
    username: str
    full_name: str
    count: int
    labels: str


def scope_of(scope) -> Tuple[Optional[League], Optional[Team], Optional[Club]]:
    if isinstance(scope, League):
        return scope, None, None
    if isinstance(scope, Club):
        return None, None, scope
    if isinstance(scope, Team):
        return None, scope, None
    raise TypeError(f"a league, a club or a team, not {type(scope).__name__}")


def label_of(preset: Optional[str], action: Optional[str]) -> str:
    if preset:
        return catalogue.label_for(catalogue.PRESETS[preset])
    return catalogue.label_for(catalogue.ACTIONS[action])


def _people_leagues(actor: Actor) -> Tuple[bool, Set[int], Set[int], Set[int]]:
    """``(everywhere, league ids, team ids, club ids)`` where the actor holds
    people.manage."""
    everywhere, leagues, teams, clubs = False, set(), set(), set()
    for held in grants_for(actor):
        if PEOPLE not in held.actions:
            continue
        if held.scope == catalogue.PLATFORM:
            everywhere = True
        elif held.scope == catalogue.LEAGUE:
            leagues.add(held.league_id)
        elif held.scope == catalogue.CLUB:
            clubs.add(held.club_id)
        else:
            teams.add(held.team_id)
    return everywhere, leagues, teams, clubs


def team_leagues(actor: Actor, team_id: int) -> FrozenSet[int]:
    """The leagues ``L`` with the team in SLT(L, current season of L) (D10), among
    its current leagues (D32). Cached per request; two queries at most."""
    key = ("current_season_leagues", team_id)
    found = actor.cache.get(key)
    if found is None:
        found = _team_leagues(current_leagues(actor, team_id), team_id)
        actor.cache[key] = found
    return found


def _team_leagues(leagues: FrozenSet[int], team_id: int) -> FrozenSet[int]:
    """The leagues among ``leagues`` whose current season (D10, D52:
    ``gamedays.service.season.current_season``) lists the team: two queries
    per league (a team is current in one league, rarely two)."""
    return frozenset(
        league_id for league_id in leagues if _in_current_season(league_id, team_id)
    )


def _in_current_season(league_id: int, team_id: int) -> bool:
    season = current_season(league_id)
    return season is not None and (
        teams_for(league_id, season).filter(pk=team_id).exists()
    )


def prime_team_leagues(cache: dict, team_ids) -> None:
    """Fill ``cache`` with the current leagues (D32) and the current-season
    leagues (D10) of many teams at once: two queries for any number of teams,
    where ``current_leagues``/``team_leagues`` would cost two or three each.

    The rules are ``gamedays.service.season.current_league_ids`` and
    ``current_season`` (D52), applied to rows loaded together: a team's
    current leagues are those of the newest season it appears in; a league's
    current season is its newest season with an SLT row.
    """
    team_ids = {t for t in team_ids if ("current_season_leagues", t) not in cache}
    if not team_ids:
        return
    rows = list(
        SeasonLeagueTeam.teams.through.objects.filter(team_id__in=team_ids).values_list(
            "team_id", "seasonleagueteam__league_id", "seasonleagueteam__season__slug"
        )
    )
    newest_of_team: Dict[int, str] = {}
    for team_id, _league, slug in rows:
        newest_of_team[team_id] = max(newest_of_team.get(team_id, slug), slug)
    current = {
        t: frozenset(
            lg for tm, lg, slug in rows if tm == t and slug == newest_of_team[t]
        )
        for t in team_ids
        if t in newest_of_team
    }
    leagues = set().union(*current.values()) if current else set()
    newest_of_league: Dict[int, str] = {}
    for league_id, slug in SeasonLeagueTeam.objects.filter(
        league_id__in=leagues
    ).values_list("league_id", "season__slug"):
        newest_of_league[league_id] = max(newest_of_league.get(league_id, slug), slug)
    listed = set(rows)
    for team_id in team_ids:
        mine = current.get(team_id, frozenset())
        cache[("current_leagues", team_id)] = mine
        cache[("current_season_leagues", team_id)] = frozenset(
            lg for lg in mine if (team_id, lg, newest_of_league.get(lg)) in listed
        )


def reaches_team(actor: Actor, team_id: int) -> bool:
    """May the actor's ``people.manage`` act on this team under R66's season rule?

    A club-scoped ``people.manage`` reaches the club's own teams and the SG
    teams the club co-owns.
    """
    everywhere, leagues, teams, clubs = _people_leagues(actor)
    if not (everywhere or leagues or team_id in teams or clubs):
        return False  # no people.manage that could reach it: no query
    current = team_leagues(actor, team_id)
    if not current:
        return False
    if everywhere or team_id in teams or bool(current & leagues):
        return True
    return bool(clubs and (team_club_ids(actor, team_id) & clubs))


def reaches_club(actor: Actor, club_id: int) -> bool:
    """May the actor's ``people.manage`` act on this club under R66?"""
    everywhere, leagues, _teams, clubs = _people_leagues(actor)
    if club_id in clubs:
        return True
    if not (everywhere or leagues):
        return False
    return everywhere or bool(club_league_ids(actor, club_id) & leagues)


def may_grant(actor: Actor, league, team, preset=None, action=None, club=None) -> bool:
    """Would the kernel let the actor grant this, and does the scope rule hold?"""
    row = Grant(preset=preset, action=action, league=league, team=team, club=club)
    try:
        derive_and_validate(row)
        # subject 0 names nobody: the self-grant test is made on the real subject
        check_grant(actor, 0, row)
    except (DelegationError, ValueError):
        return False
    if club is not None:
        return reaches_club(actor, club.pk)
    return team is None or reaches_team(actor, team.pk)


def options(actor: Actor, scope) -> Tuple[List[Option], List[Option]]:
    """``(presets, single actions)`` the actor may grant in ``scope`` (R66).

    No query beyond the actor's cached grants and a team's or club's (cached)
    leagues.
    """
    league, team, club = scope_of(scope)
    if team is not None and not reaches_team(actor, team.pk):
        return [], []
    if club is not None and not reaches_club(actor, club.pk):
        return [], []
    scope_type = catalogue.scope_type_of(
        league.pk if league else None,
        team.pk if team else None,
        club.pk if club else None,
    )
    presets = [
        Option(key, catalogue.label_for(catalogue.PRESETS[key]), True)
        for key in OFFERED_PRESETS
        if catalogue.PRESETS[key].scope == scope_type
        and may_grant(actor, league, team, preset=key, club=club)
    ]
    actions = [
        Option(key, catalogue.label_for(catalogue.ACTIONS[key]), False)
        for key in catalogue.GRANTABLE_ACTIONS
        if scope_type in catalogue.ACTIONS[key].scopes
        and may_grant(actor, league, team, action=key, club=club)
    ]
    return presets, actions


def _active_league_holders(league_id: int) -> Set[int]:
    """Pks of the active ``people.manage`` grants of a league (the last-holder rule)."""
    return set(
        Grant.objects.filter(league_id=league_id, user__is_active=True)
        .filter(Q(preset="LEAGUE_ADMIN") | Q(action=PEOPLE))
        .values_list("pk", flat=True)
    )


def _active_club_holders(club_id: int) -> Set[int]:
    """Pks of the active ``people.manage`` grants of a club (the last-holder rule)."""
    return set(
        Grant.objects.filter(club_id=club_id, user__is_active=True)
        .filter(Q(preset="CLUB_MANAGER") | Q(action=PEOPLE))
        .values_list("pk", flat=True)
    )


def _revocable(actor: Actor, grant: Grant, holders: Optional[Set[int]]) -> bool:
    """``check_revoke`` without its per-row query: ``holders`` are the league's
    ``people.manage`` grants, loaded once per page. One's own grants are left
    to another holder (no self-demotion by mistake). ``SYSTEM_ADMIN`` is never
    managed here (F5: there is no last-platform-admin guard in the kernel)."""
    if grant.user_id == actor.user_id:
        return False
    if grant.preset == "SYSTEM_ADMIN":
        return False
    if not policy._holds(actor, PEOPLE, grant.league_id, grant.team_id, grant.club_id):
        return False
    if grant.preset == "LEAGUE_ADMIN" and not policy._holds_preset(
        actor, "LEAGUE_ADMIN", grant.league_id
    ):
        return False
    if grant.team_id is not None and not reaches_team(actor, grant.team_id):
        return False
    if holders is not None and grant.pk in holders:
        return bool(holders - {grant.pk})
    return True


def _revoke_reason(actor: Actor, grant: Grant, holders: Optional[Set[int]]) -> str:
    """Why a row shows no Entfernen (UI review #3146, LOW 16).

    Only called for a row ``_revocable`` refused, so the two everyday cases
    are named and anything else gets the short generic answer.
    """
    if grant.user_id == actor.user_id:
        return _("access.roles.revoke_reason_own")
    if grant.preset == "SYSTEM_ADMIN":
        # F5: the platform admin preset is managed by seed/console only (no
        # last-platform-admin guard in the kernel); German like the templates
        return _("Systemadmins werden nur über Seed oder Konsole verwaltet.")
    if holders is not None and grant.pk in holders and not holders - {grant.pk}:
        return _("access.roles.revoke_reason_last")
    return _("access.roles.revoke_reason_generic")


def _row(
    actor: Actor,
    row: Grant,
    holders: Optional[Set[int]],
    source: str = "",
    scope_kind: str = "",
    scope_id: Optional[int] = None,
    scope_name: str = "",
) -> GrantRow:
    """One ``Grant`` as the pages list it (revocability from the kernel rule)."""
    revocable = _revocable(actor, row, holders)
    return GrantRow(
        pk=row.pk,
        username=row.user.username,
        full_name=row.user.get_full_name(),
        key=row.preset or row.action,
        label=label_of(row.preset, row.action),
        preset=bool(row.preset),
        team_account=row.preset == "TEAM_ACCOUNT",
        source=source,
        revocable=revocable,
        revoke_reason="" if revocable else _revoke_reason(actor, row, holders),
        scope_kind=scope_kind,
        scope_id=scope_id,
        scope_name=scope_name,
        scope_key=row.scope_key,
        created_at=row.created_at,
        granted_by=row.created_by.username if row.created_by_id else "",
        user_id=row.user_id,
    )


def grants_in(actor: Actor, scope) -> List[GrantRow]:
    """The grants held in ``scope``, presets first, with their seed source.

    Three queries: the grants with their users, their newest audit rows, and
    for a league the active ``people.manage`` holders.
    """
    league, team, club = scope_of(scope)
    scope_key = catalogue.scope_key_of(
        league.pk if league else None,
        team.pk if team else None,
        club.pk if club else None,
    )
    rows = list(
        Grant.objects.filter(scope_key=scope_key)
        .select_related("user", "created_by")
        .order_by("preset", "action", "user__username")
    )
    if not rows:
        return []
    sources: Dict[Tuple[int, str], str] = {}
    for subject_id, key, source in (
        RoleAudit.objects.filter(
            scope_key=scope_key, change=RoleAudit.GRANT, subject__isnull=False
        )
        .order_by("at", "pk")
        .values_list("subject_id", "preset_or_action", "source")
    ):
        sources[(subject_id, key)] = source  # the newest grant row wins
    holders = (
        _active_league_holders(league.pk)
        if league is not None
        else _active_club_holders(club.pk) if club is not None else None
    )
    if league is not None:
        scope_kind, scope_id, scope_name = "league", league.pk, league.name
    elif club is not None:
        scope_kind, scope_id, scope_name = "club", club.pk, club.name
    else:
        scope_kind, scope_id = "team", team.pk
        scope_name = team.description or team.name
    result = [
        _row(
            actor,
            row,
            holders,
            sources.get((row.user_id, row.preset or row.action), ""),
            scope_kind,
            scope_id,
            scope_name,
        )
        for row in rows
    ]
    result.sort(key=lambda r: (not r.preset, r.label, r.username))
    return result


def platform_options(actor: Actor) -> List[Option]:
    """The platform presets the actor may grant here (F5: only the officials
    coordination; ``SYSTEM_ADMIN`` stays seed/console)."""
    return [
        Option(key, catalogue.label_for(catalogue.PRESETS[key]), True)
        for key in OFFERED_PLATFORM_PRESETS
        if may_grant(actor, None, None, preset=key)
    ]


def platform_grants_in(actor: Actor) -> List[GrantRow]:
    """Every ``sys`` grant (F5), presets first. Two queries: the grants with
    their users and the newest audit rows."""
    rows = list(
        Grant.objects.filter(scope_key="sys")
        .select_related("user", "created_by")
        .order_by("preset", "user__username")
    )
    if not rows:
        return []
    sources: Dict[Tuple[int, str], str] = {}
    for subject_id, key, source in (
        RoleAudit.objects.filter(
            scope_key="sys", change=RoleAudit.GRANT, subject__isnull=False
        )
        .order_by("at", "pk")
        .values_list("subject_id", "preset_or_action", "source")
    ):
        sources[(subject_id, key)] = source
    result = [
        _row(
            actor,
            row,
            None,
            sources.get((row.user_id, row.preset or row.action), ""),
            "platform",
            None,
            "Plattform",
        )
        for row in rows
    ]
    result.sort(key=lambda r: (not r.preset, r.label, r.username))
    return result


def grant_platform(actor: Actor, identifier: str, key: str) -> Grant:
    """F5: grant an offered platform preset (``OFFICIALS_COORDINATOR``)."""
    if key not in OFFERED_PLATFORM_PRESETS:
        raise RoleError(_("access.roles.role_not_offered"))
    kind = {"preset": key}
    subject = find_user(identifier)
    if subject.pk == actor.user_id:
        raise RoleError(_("access.roles.self_grant"))
    if not may_grant(actor, None, None, preset=key):
        raise RoleError(NOT_ALLOWED)
    check_subject(subject, kind)
    try:
        row, created = Grant.objects.grant(subject, by=actor.user, preset=key)
    except DelegationError as error:
        raise RoleError(NOT_ALLOWED) from error
    if not created:
        raise RoleError(_("access.roles.already_granted") % {"user": subject.username})
    return row


@transaction.atomic
def revoke_grant(
    actor: Actor, grant_pk: int, *, scope_key: str = "", user_id: Optional[int] = 0
) -> Grant:
    """F5: remove one grant by pk from the per-user or platform page. The same
    kernel rules hold (``_revocable``/``check_revoke``); the league's or club's
    ``people.manage`` rows are locked first like in ``revoke``."""
    query = Grant.objects.select_related("user", "created_by").filter(pk=grant_pk)
    if scope_key:
        query = query.filter(scope_key=scope_key)
    if user_id:
        query = query.filter(user_id=user_id)
    row = query.first()
    if row is None:
        raise RoleError(_("access.roles.not_found"))
    if row.league_id is not None:
        list(
            Grant.objects.select_for_update()
            .filter(league_id=row.league_id)
            .filter(Q(preset="LEAGUE_ADMIN") | Q(action=PEOPLE))
            .values_list("pk", flat=True)
        )
    elif row.club_id is not None:
        list(
            Grant.objects.select_for_update()
            .filter(club_id=row.club_id)
            .filter(Q(preset="CLUB_MANAGER") | Q(action=PEOPLE))
            .values_list("pk", flat=True)
        )
    holders = (
        _active_league_holders(row.league_id)
        if row.league_id is not None
        else _active_club_holders(row.club_id) if row.club_id is not None else None
    )
    if not _revocable(actor, row, holders):
        raise RoleError(_("access.roles.revoke_not_allowed"))
    try:
        Grant.objects.revoke(row, by=actor.user)
    except DelegationError as error:
        raise RoleError(NOT_ALLOWED) from error
    except Grant.DoesNotExist as error:
        raise RoleError(_("access.roles.not_found")) from error
    return row


def _holds_people(row: Grant) -> bool:
    return PEOPLE in catalogue.actions_of(row.preset, row.action)


def _league_scope(league: League) -> Tuple[List[int], Set[int]]:
    """The team pks and club pks of a league's current season (incl. SG clubs)."""
    teams = teams_of(league)
    team_ids = [t.pk for t in teams]
    club_ids = {t.club_id for t in teams if t.club_id}
    sg_ids = [t.pk for t in teams if t.is_sg]
    if sg_ids:
        through = Team._meta.get_field("sg_clubs").remote_field.through
        club_ids |= set(
            through.objects.filter(team_id__in=sg_ids).values_list("club_id", flat=True)
        )
    return team_ids, club_ids


def _may_see_grant(actor: Actor, row: Grant) -> bool:
    """Does the actor hold ``people.manage`` in the grant's scope? (F5
    follow-up: the per-user page shows only grants the actor can manage.)"""
    return policy._holds(actor, PEOPLE, row.league_id, row.team_id, row.club_id)


def grants_of(actor: Actor, subject, league: Optional[League] = None) -> List[GrantRow]:
    """F5: every grant of ``subject`` across platform, leagues, clubs and teams
    that the actor can manage, optionally only the ones in ``league`` (its
    scope, teams and clubs).

    One grants query, one audit-sources query, up to three name lookups (only
    for the ids present) and the holders of any league/club ``people.manage``
    grant (once per scope).
    """
    rows = list(
        Grant.objects.filter(user=subject)
        .select_related("user", "created_by")
        .order_by("scope_key", "preset", "action", "pk")
    )
    if league is not None:
        team_ids, club_ids = _league_scope(league)
        team_ids = set(team_ids)
        rows = [
            row
            for row in rows
            if row.league_id == league.pk
            or row.team_id in team_ids
            or row.club_id in club_ids
        ]
    rows = [row for row in rows if _may_see_grant(actor, row)]
    leagues = League.objects.in_bulk({r.league_id for r in rows if r.league_id})
    clubs = Club.objects.in_bulk({r.club_id for r in rows if r.club_id})
    teams = Team.objects.in_bulk({r.team_id for r in rows if r.team_id})
    sources: Dict[Tuple[str, str], str] = {}
    for scope_key, key, source in (
        RoleAudit.objects.filter(
            subject_id=subject.pk, change=RoleAudit.GRANT, subject__isnull=False
        )
        .order_by("at", "pk")
        .values_list("scope_key", "preset_or_action", "source")
    ):
        sources[(scope_key, key)] = source
    # the revocability check's team season rule: batched once (two queries)
    # instead of two per distinct team
    if teams:
        prime_team_leagues(actor.cache, teams.keys())
    holder_cache: Dict[Tuple[str, int], Set[int]] = {}
    result = []
    for row in rows:
        if row.league_id is not None:
            scope_kind, scope_id, scope_name = (
                "league",
                row.league_id,
                leagues[row.league_id].name,
            )
        elif row.club_id is not None:
            scope_kind, scope_id, scope_name = (
                "club",
                row.club_id,
                clubs[row.club_id].name,
            )
        elif row.team_id is not None:
            team = teams[row.team_id]
            scope_kind, scope_id, scope_name = (
                "team",
                row.team_id,
                team.description or team.name,
            )
        else:
            scope_kind, scope_id, scope_name = "platform", None, "Plattform"
        holders = None
        if _holds_people(row):
            if row.league_id is not None:
                key = ("league", row.league_id)
                if key not in holder_cache:
                    holder_cache[key] = _active_league_holders(row.league_id)
                holders = holder_cache[key]
            elif row.club_id is not None:
                key = ("club", row.club_id)
                if key not in holder_cache:
                    holder_cache[key] = _active_club_holders(row.club_id)
                holders = holder_cache[key]
        result.append(
            _row(
                actor,
                row,
                holders,
                sources.get((row.scope_key, row.preset or row.action), ""),
                scope_kind,
                scope_id,
                scope_name,
            )
        )
    return result


def users_in_league(actor: Actor, league: League) -> List[PersonRow]:
    """F5: the active users holding a grant in the league's scope or on one of
    its teams/clubs, with their grant count and labels. Four to six queries,
    constant in the number of users."""
    team_ids, club_ids = _league_scope(league)
    rows = (
        Grant.objects.filter(user__is_active=True)
        .filter(
            Q(league_id=league.pk) | Q(team_id__in=team_ids) | Q(club_id__in=club_ids)
        )
        .select_related("user")
        .order_by("user__username")
    )
    grouped: Dict[int, dict] = {}
    for row in rows:
        entry = grouped.setdefault(
            row.user_id, {"user": row.user, "labels": set(), "count": 0}
        )
        entry["count"] += 1
        entry["labels"].add(label_of(row.preset, row.action))
    return [
        PersonRow(
            pk=entry["user"].pk,
            username=entry["user"].username,
            full_name=entry["user"].get_full_name(),
            count=entry["count"],
            labels=", ".join(sorted(entry["labels"])),
        )
        for _user_id, entry in sorted(
            grouped.items(), key=lambda item: item[1]["user"].username.casefold()
        )
    ]


def holder_counts(team_ids) -> Dict[int, int]:
    """How many people hold a role on each team, by team pk (UI review #3146,
    LOW 17): distinct active accounts with a grant scoped to the team.

    One query for any number of teams. A person with several roles counts
    once, a team account counts as the one shared login it is (D42), and an
    inactive account is not a holder. League grants are not team roles; the
    team page lists them separately.
    """
    team_ids = list(team_ids)
    if not team_ids:
        return {}
    counts: Dict[int, int] = defaultdict(int)
    for team_id, _user_id in (
        Grant.objects.filter(team_id__in=team_ids, user__is_active=True)
        .values_list("team_id", "user_id")
        .distinct()
    ):
        counts[team_id] += 1
    return dict(counts)


def teams_of(league: League) -> List[Team]:
    """The teams in SLT(league, its current season) (D10, D52) whose current
    league (D32) includes it, by name: the teams the league's admins staff.
    Three queries: the season, the teams, their SLT rows."""
    season = current_season(league)
    if season is None:
        return []
    teams = list(teams_for(league, season).select_related("club").order_by("name"))
    newest: Dict[int, str] = {}
    leagues: Dict[Tuple[int, str], Set[int]] = defaultdict(set)
    for team_id, slug, league_id in SeasonLeagueTeam.teams.through.objects.filter(
        team_id__in=[t.pk for t in teams]
    ).values_list(
        "team_id", "seasonleagueteam__season__slug", "seasonleagueteam__league_id"
    ):
        newest[team_id] = max(newest.get(team_id, slug), slug)
        leagues[(team_id, slug)].add(league_id)
    # the D32 rule of gamedays.service.season.current_league_ids, over rows
    # already loaded (one query for every team, not one per team)
    return [t for t in teams if league.pk in leagues[(t.pk, newest[t.pk])]]


def is_shared_account(user) -> bool:
    """A team account (D42) or an association account: one password, many
    people. The model's own rule (``access.models.grant``), one query."""
    return user.pk in shared_account_ids({user.pk})


def check_subject(subject, kind: dict) -> None:
    """Refuse ``people.manage`` for a shared account (D42)."""
    held = catalogue.actions_of(kind.get("preset"), kind.get("action"))
    if PEOPLE in held and is_shared_account(subject):
        raise RoleError(_("access.roles.shared_account"))


def find_user(identifier: str):
    """The active account with this username or e-mail address (case ignored)."""
    identifier = (identifier or "").strip()
    if not identifier:
        raise RoleError(_("access.roles.identifier_required"))
    matches = list(
        get_user_model()
        .objects.filter(is_active=True)
        .filter(Q(username__iexact=identifier) | Q(email__iexact=identifier))[:2]
    )
    if len(matches) != 1:
        raise RoleError(_("access.roles.ambiguous_account"))
    return matches[0]


def kind_of(key: str) -> dict:
    """``{"preset": key}`` or ``{"action": key}`` for something a page may offer."""
    if key in OFFERED_PRESETS:
        return {"preset": key}
    if key in catalogue.ACTIONS and key not in catalogue.PRESETS:
        return {"action": key}
    raise RoleError(_("access.roles.role_not_offered"))


def grant(actor: Actor, scope, identifier: str, key: str) -> Grant:
    """Grant preset or action ``key`` in ``scope`` to the account named by
    ``identifier``; R66 is the kernel's (``Grant.objects.grant``)."""
    league, team, club = scope_of(scope)
    kind = kind_of(key)
    subject = find_user(identifier)
    if subject.pk == actor.user_id:
        raise RoleError(_("access.roles.self_grant"))
    if not may_grant(actor, league, team, club=club, **kind):
        raise RoleError(NOT_ALLOWED)
    check_subject(subject, kind)
    try:
        row, created = Grant.objects.grant(
            subject, by=actor.user, league=league, team=team, club=club, **kind
        )
    except DelegationError as error:  # changed between the two checks
        raise RoleError(NOT_ALLOWED) from error
    if not created:
        raise RoleError(_("access.roles.already_granted") % {"user": subject.username})
    return row


@transaction.atomic
def revoke(actor: Actor, scope, grant_pk: int) -> Grant:
    """Remove the grant ``grant_pk`` held in ``scope``; R66 and the last-holder
    rule are the kernel's (``Grant.objects.revoke``). The league's
    ``people.manage`` rows are locked first, so two admins removing each other
    at once cannot leave the league without one."""
    league, team, club = scope_of(scope)
    scope_key = catalogue.scope_key_of(
        league.pk if league else None,
        team.pk if team else None,
        club.pk if club else None,
    )
    if league is not None:
        list(
            Grant.objects.select_for_update()
            .filter(league=league)
            .filter(Q(preset="LEAGUE_ADMIN") | Q(action=PEOPLE))
            .values_list("pk", flat=True)
        )
    elif club is not None:
        list(
            Grant.objects.select_for_update()
            .filter(club=club)
            .filter(Q(preset="CLUB_MANAGER") | Q(action=PEOPLE))
            .values_list("pk", flat=True)
        )
    row = (
        Grant.objects.filter(pk=grant_pk, scope_key=scope_key)
        .select_related("user")
        .first()
    )
    if row is None:
        raise RoleError(_("access.roles.not_found"))
    holders = (
        _active_league_holders(league.pk)
        if league is not None
        else _active_club_holders(club.pk) if club is not None else None
    )
    if not _revocable(actor, row, holders):
        raise RoleError(_("access.roles.revoke_not_allowed"))
    try:
        Grant.objects.revoke(row, by=actor.user)
    except DelegationError as error:  # the kernel judges the stored row again
        raise RoleError(NOT_ALLOWED) from error
    except Grant.DoesNotExist as error:  # revoked meanwhile by someone else
        raise RoleError(_("access.roles.not_found")) from error
    return row


def manages_everywhere(actor: Actor) -> bool:
    """True for a platform ``people.manage`` holder (``SYSTEM_ADMIN``)."""
    everywhere, _leagues, _teams, _clubs = _people_leagues(actor)
    return everywhere


def manages_people(actor: Actor) -> bool:
    """Does the actor hold ``people.manage`` in any scope?"""
    everywhere, leagues, teams, clubs = _people_leagues(actor)
    return bool(everywhere or leagues or teams or clubs)


def managed_scopes(
    actor: Actor,
) -> Tuple[List[League], List[Team], List[Club]]:
    """The leagues, teams and clubs whose roles the actor may manage, by name.

    Leagues: ``LEAGUE_ADMIN`` (or a league ``people.manage``) grants, every
    league for ``SYSTEM_ADMIN``. Teams and clubs: own scoped grants holding
    ``people.manage``; a league admin reaches its teams and clubs from the
    league page.
    """
    everywhere, league_ids, team_ids, club_ids = _people_leagues(actor)
    leagues: List[League] = []
    if everywhere:
        leagues = list(League.objects.order_by("name"))
    elif league_ids:
        leagues = list(League.objects.filter(pk__in=league_ids).order_by("name"))
    teams = (
        list(Team.objects.filter(pk__in=team_ids).order_by("name")) if team_ids else []
    )
    clubs = (
        list(Club.objects.filter(pk__in=club_ids).order_by("name")) if club_ids else []
    )
    if club_ids:
        club_teams = Team.objects.filter(
            Q(club_id__in=club_ids) | Q(is_sg=True, sg_clubs__pk__in=club_ids)
        ).order_by("name")
        known = {team.pk for team in teams}
        teams = list(teams) + [team for team in club_teams if team.pk not in known]
    return leagues, teams, clubs
