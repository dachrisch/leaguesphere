"""Access requests with derived approvers (R4-7; R40, R66, R70, D34, D44).

**Who approves (D34).** Everyone who could grant the right under R66
(``access.service.roles.may_grant``: the kernel's rule plus the current-season
rule of the role pages), at the request's own level: for a team the team's
managers and the admins of the leagues whose current season lists the team;
for a league its admins. If nobody there could grant it, the request goes one
level up, to the ``SYSTEM_ADMIN``s; a platform preset goes to them directly.
The requester never approves their own request.

**First decision wins.** ``decide()`` locks the row; a second approver finds it
decided. Approval is ``Grant.objects.grant(..., by=<approver>)``: R66 is
checked again and ``RoleAudit`` records it, and D42 holds (a shared account
never gets ``people.manage``).

**Rules on filing.** One open request per requester, right and scope (the
model's ``open_key``); never the ``SYSTEM_ADMIN`` (or ``TEAM_ACCOUNT``) preset;
nothing the requester already holds there; only where the scope's ``people``
area is *on* (D33: nothing is filed while it is *off* or in *shadow*). Open
requests expire after 14 days (``expire_access_requests``; an expired row
also counts as closed before the command runs).
"""

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Set, Tuple

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from access import actions as catalogue
from access.models import AccessRequest, Grant
from access.policy import DelegationError, Held, grants_for
from access.predicates import club_league_ids, team_club_ids
from access.service import roles
from access.service.roles import RoleError
from access.service.rollout import modes_for
from core.authz import ON, Actor, mode_for
from notifications.service import notify, resolve
from gamedays.models import Club, League, Team

# What a user may ask for, per scope type (D44); never SYSTEM_ADMIN.
REQUESTABLE_PRESETS = {
    catalogue.TEAM: ("TEAM_MANAGER", "SCOREKEEPER"),
    catalogue.LEAGUE: ("LEAGUE_ADMIN",),
    catalogue.CLUB: ("CLUB_MANAGER",),
    catalogue.PLATFORM: ("OFFICIALS_COORDINATOR",),
}
PEOPLE = "people.manage"
# Open requests a user may have at once: a request lands in other people's
# inboxes, so one account must not flood them.
MAX_OPEN = 10


class RequestError(ValueError):
    """A request that cannot be filed or decided; the message is for the user."""


@dataclass(frozen=True)
class Target:
    """What is asked for: a preset or an action, in a scope."""

    preset: Optional[str]
    action: Optional[str]
    league: Optional[League]
    team: Optional[Team]
    club: Optional[Club] = None

    @property
    def scope(self):
        return self.club or self.team or self.league

    @property
    def kind(self) -> dict:
        return {"preset": self.preset} if self.preset else {"action": self.action}


def parse_scope(scope_key: str):
    """``(league, team)`` for ``league:<id>``, ``team:<id>`` or ``sys``; a scope
    that does not exist is ``LookupError`` (the caller answers 404)."""
    league, team, club = parse_scope_parts(scope_key)
    if club is not None:
        raise LookupError(scope_key)
    return league, team


def parse_scope_parts(scope_key: str):
    """``(league, team, club)`` for a stored scope key; ``LookupError`` if
    malformed or unknown."""
    kind, _unused, pk = (scope_key or "").partition(":")
    if kind == "sys" and not pk:
        return None, None, None
    if kind in ("league", "team", "club") and pk.isdigit():
        model = {"league": League, "team": Team, "club": Club}[kind]
        found = model.objects.filter(pk=int(pk)).first()
        if found is not None:
            if kind == "league":
                return found, None, None
            if kind == "team":
                return None, found, None
            return None, None, found
    raise LookupError(scope_key)


def target(key: str, league=None, team=None, club=None) -> Target:
    """Validate ``key`` for the scope; ``RequestError`` if it cannot be asked for."""
    scope_type = catalogue.scope_type_of(
        league.pk if league else None,
        team.pk if team else None,
        club.pk if club else None,
    )
    if key in catalogue.PRESETS:
        if key not in REQUESTABLE_PRESETS[scope_type]:
            raise RequestError(_("access.requests.role_not_requestable"))
        return Target(key, None, league, team, club)
    definition = catalogue.ACTIONS.get(key)
    if definition is None or definition.public_read:
        raise RequestError(_("access.requests.unknown_action"))
    if scope_type == catalogue.PLATFORM:
        # platform rights are asked for as a preset only (D44), never one by one
        raise RequestError(_("access.requests.action_not_requestable"))
    if scope_type not in definition.scopes:
        raise RequestError(_("access.requests.action_unknown"))
    return Target(None, key, league, team, club)


def area_on(actor: Actor, scope) -> bool:
    """Is the ``people`` area *on* for the scope? A platform scope follows the
    league rows: *on* once any league's ``people`` area is *on* (the go-live
    switches all of them together, D33)."""
    if scope is not None:
        return mode_for(actor, PEOPLE, scope, None) == ON
    return any(
        mode == ON and area == "people"
        for (_key, area), mode in modes_for(actor).items()
    )


def _holds_already(actor: Actor, t: Target) -> bool:
    keys = catalogue.actions_of(t.preset, t.action)
    league_id = t.league.pk if t.league else None
    team_id = t.team.pk if t.team else None
    club_id = t.club.pk if t.club else None
    return any(
        (h.preset == t.preset if t.preset else keys <= h.actions)
        and (h.league_id, h.team_id, h.club_id) == (league_id, team_id, club_id)
        for h in grants_for(actor)
    )


def _checked(t: Target) -> Target:
    """``t`` validated again by ``target()``: whatever built it, a request is
    never for ``SYSTEM_ADMIN`` or ``TEAM_ACCOUNT``, nor a right outside its scope."""
    return target(t.preset or t.action, t.league, t.team, t.club)


def file(actor: Actor, t: Target, reason: str = "") -> AccessRequest:
    """File a request for ``t`` in the actor's own name."""
    if not actor.is_user:
        raise RequestError(_("access.requests.login_required"))
    t = _checked(t)
    with transaction.atomic():
        # the requester's own row, locked: two filings at once cannot both
        # pass the cap (each waits for the other's insert)
        get_user_model().objects.select_for_update().filter(pk=actor.user_id).exists()
        if (
            AccessRequest.objects.open().filter(requester=actor.user).count()
            >= MAX_OPEN
        ):
            raise RequestError(_("access.requests.too_many_open") % {"max": MAX_OPEN})
        return _file(actor, t, reason)


def _file(actor: Actor, t: Target, reason: str) -> AccessRequest:
    if not area_on(actor, t.scope):
        raise RequestError(_("access.requests.not_enabled"))
    if _holds_already(actor, t):
        raise RequestError(_("access.requests.already_held"))
    try:  # D42: it could never be approved
        roles.check_subject(actor.user, t.kind)
    except RoleError as error:
        raise RequestError(str(error))
    row = AccessRequest(
        requester=actor.user,
        league=t.league,
        team=t.team,
        club=t.club,
        reason=(reason or "").strip()[:500],
        **t.kind,
    )
    if _insert(row):
        _notify_created(actor, t, row)
        return row
    # an expired row keeps its open_key until the command ran: close it, retry
    now = timezone.now()
    expired_pks = list(
        AccessRequest.objects.filter(
            open_key=row.open_key, expires_at__lte=now
        ).values_list("pk", flat=True)
    )
    closed = AccessRequest.objects.filter(
        open_key=row.open_key, expires_at__lte=now
    ).update(state=AccessRequest.EXPIRED, open_key=None, decided_at=now)
    if closed:
        for expired_pk in expired_pks:
            resolve(f"access_request:{expired_pk}")
    if closed and _insert(row):
        _notify_created(actor, t, row)
        return row
    raise RequestError(_("access.requests.already_requested"))


def _right_label(t: Target) -> str:
    if t.preset:
        return str(catalogue.PRESETS[t.preset].label_de)
    return str(catalogue.ACTIONS[t.action].label_de)


def _scope_label(t: Target) -> str:
    if t.club is not None:
        return t.club.name
    if t.team is not None:
        return t.team.description or t.team.name
    if t.league is not None:
        return t.league.name
    return _("access.display.platform")


def _notify_created(actor: Actor, t: Target, row: AccessRequest) -> None:
    approvers = approvers_for(t, requester_id=actor.user_id)
    requester = getattr(actor.user, "username", "") or ""
    notify(
        "access.request_created",
        users=approvers,
        params={
            "requester": requester,
            "right": _right_label(t),
            "scope": _scope_label(t),
        },
        url="/access/inbox/",
        subject=f"access_request:{row.pk}",
        actor=actor.user,
    )


def _notify_decided(actor: Actor, row: AccessRequest, approve: bool) -> None:
    t = _target_of(row)
    resolve(f"access_request:{row.pk}")
    notify(
        "access.request_approved" if approve else "access.request_denied",
        users=[row.requester],
        params={"right": _right_label(t), "scope": _scope_label(t)},
        url="/access/my/",
        actor=actor.user,
    )


def _insert(row: AccessRequest) -> bool:
    """Save the new row; ``False`` when an open twin holds its ``open_key``."""
    try:
        with transaction.atomic():
            row.save()
    except IntegrityError:
        row.pk = None
        return False
    return True


def withdraw(actor: Actor, pk: int) -> int:
    """Withdraw one's own open request. A conditional update, so it can never
    overwrite a decision an approver committed meanwhile."""
    changed = AccessRequest.objects.filter(
        pk=pk, requester_id=actor.user_id, state=AccessRequest.OPEN
    ).update(state=AccessRequest.WITHDRAWN, open_key=None, decided_at=timezone.now())
    if not changed:
        raise RequestError(_("access.requests.not_open"))
    resolve(f"access_request:{pk}")
    return pk


# --- approvers ---------------------------------------------------------------


def _candidate_actors(user_ids: Iterable[int], shared: dict = None) -> List[Actor]:
    """One actor per user, their grants loaded in one query (not one per user).

    ``shared`` holds cache entries every candidate shares (a team's current
    and current-season leagues), so they are looked up once, not per user.
    """
    user_ids = sorted(set(user_ids))
    if not user_ids:
        return []
    held = {pk: [] for pk in user_ids}
    for user_id, p, a, lg, tm, cl, assoc in Grant.objects.filter(
        user_id__in=user_ids
    ).values_list(
        "user_id",
        "preset",
        "action",
        "league_id",
        "team_id",
        "club_id",
        "association_id",
    ):
        held[user_id].append(Held(catalogue.actions_of(p, a), lg, tm, p, cl, assoc))
    users = get_user_model().objects.filter(pk__in=user_ids, is_active=True)
    actors = []
    for user in users:
        actor = Actor(user=user)
        actor.cache.update(shared or {})
        actor.cache["grants"] = tuple(held[user.pk])
        actors.append(actor)
    return actors


def _can_grant(actor: Actor, t: Target) -> bool:
    return roles.may_grant(actor, t.league, t.team, club=t.club, **t.kind)


def approvers_for(t: Target, requester_id: Optional[int] = None) -> List:
    """The users who decide a request for ``t``: its own level, else one up."""
    lookup = Actor()  # no user: only its cache, shared with every candidate
    if t.team is not None:
        leagues = roles.team_leagues(lookup, t.team.pk)
        clubs = team_club_ids(lookup, t.team.pk, t.team)
        own = Q(team=t.team) | Q(league_id__in=leagues) | Q(club_id__in=clubs)
    elif t.club is not None:
        leagues = club_league_ids(lookup, t.club.pk)
        own = Q(club=t.club) | Q(league_id__in=leagues)
    elif t.league is not None:
        own = Q(league=t.league)
    else:
        own = Q(pk__in=[])
    holders = (
        Grant.objects.filter(own)
        .filter(
            Q(preset__in=("TEAM_MANAGER", "LEAGUE_ADMIN", "CLUB_MANAGER"))
            | Q(action=PEOPLE)
        )
        .exclude(user_id=requester_id)
        .values_list("user_id", flat=True)
    )
    found = [
        a.user for a in _candidate_actors(holders, lookup.cache) if _can_grant(a, t)
    ]
    if found:
        return sorted(found, key=lambda u: u.username)
    admins = (
        Grant.objects.filter(preset="SYSTEM_ADMIN")
        .exclude(user_id=requester_id)
        .values_list("user_id", flat=True)
    )
    return sorted(
        (a.user for a in _candidate_actors(admins, lookup.cache) if _can_grant(a, t)),
        key=lambda u: u.username,
    )


def _is_system_admin(actor: Actor) -> bool:
    return any(h.preset == "SYSTEM_ADMIN" for h in grants_for(actor))


def _target_of(row: AccessRequest) -> Target:
    return Target(row.preset, row.action, row.league, row.team, row.club)


def may_decide(actor: Actor, row: AccessRequest) -> bool:
    """Is the actor one of the request's approvers?"""
    if row.requester_id == actor.user_id:
        return False
    t = _target_of(row)
    if not _can_grant(actor, t):
        return False
    if not _is_system_admin(actor):
        return True  # a league or team holder who can grant it: its own level
    return actor.user_id in {u.pk for u in approvers_for(t, row.requester_id)}


def _candidates(actor: Actor):
    """The open requests the actor might decide, oldest first, as a queryset
    (``None`` when the actor holds no ``people.manage``): the scopes their
    grants reach. Who of them the actor decides is ``_decider``'s."""
    if not actor.is_user:
        return None
    held = [h for h in grants_for(actor) if PEOPLE in h.actions]
    if not held:
        return None
    rows = AccessRequest.objects.open().select_related(
        "requester", "league", "team", "club"
    )
    if not any(h.scope == catalogue.PLATFORM for h in held):
        leagues = {h.league_id for h in held if h.scope == catalogue.LEAGUE}
        teams = {h.team_id for h in held if h.scope == catalogue.TEAM}
        clubs = {h.club_id for h in held if h.scope == catalogue.CLUB}
        rows = rows.filter(
            Q(league_id__in=leagues)
            | Q(team_id__in=teams)
            | Q(club_id__in=clubs)
            | Q(team__seasonleagueteam__league_id__in=leagues)
            | Q(club__teams__seasonleagueteam__league_id__in=leagues)
            # F4: a club manager approves team requests for the club's own
            # teams and the SG teams the club co-owns (approvers_for reaches
            # them through team_club_ids; the inbox must list them too).
            | Q(team__club_id__in=clubs)
            | Q(team__is_sg=True, team__sg_clubs__pk__in=clubs)
        ).distinct()
    return rows.exclude(requester_id=actor.user_id).order_by("created_at", "pk")


def _lower_approvers(rows, cache: dict) -> Dict[int, Set[int]]:
    """``{request pk: users who could grant it at its own level}``, for many
    rows at once: three queries (the holders, their grants, the users), with
    the teams' leagues taken from ``cache`` (primed by the caller)."""
    teams = {r.team_id for r in rows if r.team_id}
    clubs = {r.club_id for r in rows if r.club_id}
    leagues = {r.league_id for r in rows if r.league_id}
    for team_id in teams:
        leagues |= cache[("current_season_leagues", team_id)]
    lookup = Actor(cache=cache)
    club_reach = {club_id: club_league_ids(lookup, club_id) for club_id in clubs}
    for reach in club_reach.values():
        leagues |= reach
    holders = list(
        Grant.objects.filter(
            Q(team_id__in=teams) | Q(club_id__in=clubs) | Q(league_id__in=leagues)
        )
        .filter(
            Q(preset__in=("TEAM_MANAGER", "LEAGUE_ADMIN", "CLUB_MANAGER"))
            | Q(action=PEOPLE)
        )
        .values_list("user_id", "league_id", "team_id", "club_id")
    )
    actors = {a.user_id: a for a in _candidate_actors({h[0] for h in holders}, cache)}
    found: Dict[int, Set[int]] = {}
    for row in rows:
        if row.team_id:
            reach = cache[("current_season_leagues", row.team_id)]
        elif row.club_id:
            reach = club_reach.get(row.club_id, frozenset())
        else:
            reach = {row.league_id}
        t = _target_of(row)
        found[row.pk] = {
            user_id
            for user_id, league_id, team_id, club_id in holders
            if user_id != row.requester_id
            and user_id in actors
            and (
                (team_id is not None and team_id == row.team_id)
                or (club_id is not None and club_id == row.club_id)
                or (league_id is not None and league_id in reach)
            )
            and _can_grant(actors[user_id], t)
        }
    return found


def _decider(actor: Actor, rows):
    """``may_decide`` and the area check for many rows with a constant number
    of queries: the rows' teams are primed into the actor's cache once, and a
    ``SYSTEM_ADMIN``'s escalation rule loads the lower approvers once."""
    roles.prime_team_leagues(actor.cache, {r.team_id for r in rows if r.team_id})
    for club_id in {r.club_id for r in rows if r.club_id}:
        club_league_ids(actor, club_id)
    system_admin = _is_system_admin(actor)
    lower = _lower_approvers(rows, actor.cache) if system_admin else {}

    def decides(row) -> bool:
        if not area_on(actor, row.scope) or not _can_grant(actor, _target_of(row)):
            return False
        if not system_admin:
            return True  # a league or team holder who can grant it: its level
        # escalated (nobody below can grant it), or the actor is below too
        return not lower[row.pk] or actor.user_id in lower[row.pk]

    return decides


def inbox(actor: Actor) -> List[AccessRequest]:
    """Open requests the actor may decide, oldest first (the badge counts them)."""
    rows = _candidates(actor)
    if rows is None:
        return []
    rows = list(rows)
    decides = _decider(actor, rows)
    return [row for row in rows if decides(row)]


def inbox_page(actor: Actor, number, per_page: int):
    """One page of the inbox, paginated in the database: the candidates are
    sliced first and only that page is decided (constant queries per page).
    A candidate the actor may not decide is left out of its page, so a page
    can show fewer than ``per_page`` rows; the page count counts candidates."""
    from django.core.paginator import Paginator

    rows = _candidates(actor)
    page = Paginator(
        rows if rows is not None else AccessRequest.objects.none(), per_page
    ).get_page(number)
    listed = list(page.object_list)
    decides = _decider(actor, listed)
    page.object_list = [row for row in listed if decides(row)]
    return page


def decide(actor: Actor, pk: int, approve: bool, note: str = "") -> AccessRequest:
    """Approve or deny; the first decision wins (the row is locked)."""
    with transaction.atomic():
        row = (
            AccessRequest.objects.select_for_update().filter(pk=pk).first()
        )  # this row only: its requester, league and team load after the lock
        if row is None or not row.is_open:
            raise RequestError(_("access.requests.already_decided"))
        if not area_on(actor, row.scope) or not may_decide(actor, row):
            raise RequestError(_("access.requests.cannot_decide"))
        if approve:
            t = _checked(_target_of(row))  # a stored row is validated again
            try:
                roles.check_subject(row.requester, t.kind)  # D42
            except RoleError as error:
                raise RequestError(str(error))
            try:
                Grant.objects.grant(
                    row.requester,
                    by=actor.user,
                    league=t.league,
                    team=t.team,
                    club=t.club,
                    **t.kind,
                )
            except DelegationError:  # R66 again, at the moment of approval
                raise RequestError(roles.NOT_ALLOWED)
        row.state = AccessRequest.APPROVED if approve else AccessRequest.DENIED
        row.decided_by, row.decided_at = actor.user, timezone.now()
        row.note = (note or "").strip()[:500]
        row.save(update_fields=["state", "decided_by", "decided_at", "note"])
        _notify_decided(actor, row, approve)
    return row


def expire(now=None) -> int:
    """Close every open request past its 14 days; returns how many."""
    now = now or timezone.now()
    pks = list(
        AccessRequest.objects.filter(
            state=AccessRequest.OPEN, expires_at__lte=now
        ).values_list("pk", flat=True)
    )
    changed = AccessRequest.objects.filter(
        pk__in=pks, state=AccessRequest.OPEN, expires_at__lte=now
    ).update(state=AccessRequest.EXPIRED, open_key=None, decided_at=now)
    for pk in pks:
        resolve(f"access_request:{pk}")
    return changed


def mine(actor: Actor) -> Tuple[List[Held], List[AccessRequest]]:
    """The actor's own grants and requests (the "my access" page)."""
    return list(grants_for(actor)), list(
        AccessRequest.objects.filter(requester_id=actor.user_id).select_related(
            "league", "team", "club", "decided_by"
        )[:50]
    )


@dataclass(frozen=True)
class ScopeChoice:
    """A league or team the free form offers (D44)."""

    key: str  # league:<id> or team:<id>
    label: str


def requestable_scopes(actor: Actor) -> List[Tuple[str, List[ScopeChoice]]]:
    """Per league whose ``people`` area is *on*: the league and the teams of its
    newest season, by name. Two queries (the rollout rows are cached)."""
    on = sorted(
        int(key.split(":", 1)[1])
        for (key, area), mode in modes_for(actor).items()
        if area == "people" and mode == ON and key.startswith("league:")
    )
    if not on:
        return []
    names = dict(League.objects.filter(pk__in=on).values_list("pk", "name"))
    rows = list(
        Team.objects.filter(seasonleagueteam__league_id__in=on)
        .values_list(
            "seasonleagueteam__league_id",
            "seasonleagueteam__season__slug",
            "pk",
            "name",
        )
        .distinct()
    )
    newest = {}
    for league_id, season, _pk, _name in rows:
        newest[league_id] = max(newest.get(league_id, season), season)
    result = []
    for league_id in sorted(names, key=names.get):
        teams = sorted(
            {
                (name, pk)
                for lg, season, pk, name in rows
                if lg == league_id and season == newest[league_id]
            }
        )
        choices = [
            ScopeChoice(
                f"league:{league_id}",
                _("access.requests.scope_league") % {"name": names[league_id]},
            )
        ]
        choices += [
            ScopeChoice(f"team:{pk}", _("access.requests.scope_team") % {"name": name})
            for name, pk in teams
        ]
        result.append((names[league_id], choices))
    return result


def inbox_count(actor: Actor) -> int:
    """How many requests wait for the actor (the approver badge)."""
    return len(inbox(actor))


def manages_people(actor: Actor) -> bool:
    """Does the actor hold ``people.manage`` anywhere (could approve at all)?"""
    return any(PEOPLE in h.actions for h in grants_for(actor))
