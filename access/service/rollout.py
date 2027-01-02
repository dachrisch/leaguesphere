"""Rollout lookups and changes (R1-8, D33).

``rollout_mode_for`` is registered with ``core.authz`` and answers ``decide()``;
``set_rollout`` is the single write path used by the admin action and the
``set_rollout`` command (the break-glass that works without the web admin).
"""

from typing import Any, Dict, List, Optional, Tuple, Union

from django.db import transaction

from access import actions as catalogue
from access import predicates
from access.models import Grant, LeagueRollout, RolloutAudit
from core.authz import MODES, OFF, ON, SHADOW, Actor
from gameday_designer.models import ScheduleTemplate
from gamedays.models import Association, League

_ORDER = {OFF: 0, SHADOW: 1, ON: 2}
# Areas that must stay *on* in a league whose team accounts are retired: the
# legacy checks there use `username == team.name` and would lock out the personal
# team managers. `misc` is platform-wide, so any such league pins it too.
PINNED_LEAGUE_AREAS = ("scoring", "rosters")
PINNED_PLATFORM_AREAS = ("misc",)
# `area="all"` leaves `team-accounts` alone (its retirement command), and a
# bulk *on* also leaves the platform `admin` area alone: it needs its two
# system admins first (R4-6), so a go-live must not flip that gate as a side
# effect. Shadowing or switching off may include it.
OWN_SWITCH_AREAS = ("team-accounts",)


class RolloutError(ValueError):
    """A refused rollout change."""


def modes_for(actor: Actor) -> Dict[Tuple[str, str], str]:
    """Every stored switch as ``{(scope_key, area): mode}``: one query per request."""
    modes = actor.cache.get("rollout")
    if modes is None:
        modes = {
            (scope_key, area): mode
            for scope_key, area, mode in LeagueRollout.objects.values_list(
                "scope_key", "area", "mode"
            )
        }
        actor.cache["rollout"] = modes
    return modes


def live_areas(actor: Actor) -> frozenset:
    """The areas with at least one row in *shadow* or *on* (platform rows too).

    Built from this request's cached rows and kept on this request's actor
    only, so a switch still takes effect on the next request. *Off* then costs
    the rows query alone: an object's leagues (a team's current leagues are a
    query) are looked up only where a switch is live.
    """
    live = actor.cache.get("rollout_live")
    if live is None:
        live = frozenset(
            area for (_, area), mode in modes_for(actor).items() if mode != OFF
        )
        actor.cache["rollout_live"] = live
    return live


def rollout_mode_for(actor: Actor, action: str, obj: Any, league: Any) -> str:
    """The mode that decides ``action`` on ``obj``.

    A public read never depends on the switch (*on*). A platform area uses the
    platform row. A league area follows the object's own league (a game its
    gameday's, a team its current leagues); when an object spans several leagues
    the lowest mode wins; an object with no league, or a missing row, is *off*.
    With an object, only the object's own leagues count: the active league
    (``league``) is ignored, so switching it can never send an *on* league's
    object back to the legacy rule (R3-2). The active league names the league
    of an object-less check only; ``can()`` still narrows by it (D19).
    A template follows its ``league`` row, or the platform ``misc`` row when it
    has no league (R3-8).
    """
    area = catalogue.ACTION_AREA[action]
    if area is None:
        return ON
    modes = modes_for(actor)
    # ``type`` avoids evaluating a SimpleLazyObject (it would load its object)
    if type(obj) is Association:
        return modes.get(("sys", "associations"), OFF)
    if area == "templates" and isinstance(obj, ScheduleTemplate):
        # a template follows its own league; without one, the platform `misc`
        # row (R3-8). Not its sharing leagues: those only say who may act.
        if obj.league_id is None:
            return modes.get(("sys", "misc"), OFF)
        return modes.get((f"league:{obj.league_id}", area), OFF)
    if area in catalogue.PLATFORM_AREAS:
        return modes.get(("sys", area), OFF)
    if area not in live_areas(actor):
        return OFF  # every row of the area is off: no need to find the leagues
    leagues = predicates.league_ids_of(actor, obj, league if obj is None else None)
    if not leagues:
        return OFF
    return min(
        (modes.get((f"league:{pk}", area), OFF) for pk in leagues),
        key=_ORDER.__getitem__,
    )


def expected_rows() -> List[Tuple[Optional[int], str]]:
    """Every ``(league_id or None, area)`` that must exist."""
    rows: List[Tuple[Optional[int], str]] = [
        (league_id, area)
        for league_id in League.objects.values_list("pk", flat=True)
        for area in catalogue.LEAGUE_AREAS
    ]
    rows += [(None, area) for area in catalogue.PLATFORM_AREAS]
    return rows


def missing_rows() -> List[Tuple[Optional[int], str]]:
    have = {(r.league_id, r.area) for r in LeagueRollout.objects.all()}
    return [row for row in expected_rows() if row not in have]


def seed_rows(league: Optional[League] = None) -> int:
    """Create missing rows as *off*: one league's eight, or everything missing."""
    if league is not None:
        wanted = [(league.pk, area) for area in catalogue.LEAGUE_AREAS]
        have = set(
            LeagueRollout.objects.filter(league=league).values_list("league_id", "area")
        )
        todo = [row for row in wanted if row not in have]
    else:
        todo = missing_rows()
    for league_id, area in todo:
        LeagueRollout.objects.create(league_id=league_id, area=area, mode=OFF)
    return len(todo)


LeagueArg = Union[League, str, None]


def _select(
    league: LeagueArg, area: str, mode: Optional[str] = None
) -> List[LeagueRollout]:
    seed_rows()
    rows = LeagueRollout.objects.select_related("league")
    if league == "all":
        pass
    elif league in (None, "platform"):
        rows = rows.filter(league__isnull=True)
    else:
        rows = rows.filter(league=league)
    if area == "all":
        rows = rows.exclude(area__in=OWN_SWITCH_AREAS)
        if mode == ON:
            # R4-6: the admin gate is switched on its own, after its second
            # system admin exists; a bulk go-live never flips it.
            rows = rows.exclude(area="admin")
    else:
        rows = rows.filter(area=area)
    return list(rows)


def _violations(state: Dict[Tuple[str, str], str]) -> set:
    """Pinned areas below *on* where a league's team accounts are retired."""
    problems = set()
    retired = [
        scope
        for (scope, area), mode in state.items()
        if area == "team-accounts" and mode == ON
    ]
    for scope in retired:
        for area in PINNED_LEAGUE_AREAS:
            if state.get((scope, area), OFF) != ON:
                problems.add(f"{scope} {area}")
    if retired and state.get(("sys", "misc"), OFF) != ON:
        problems.add("sys misc")
    return problems


ADMIN_AREA = ("sys", "admin")


def active_system_admins() -> int:
    """Distinct active users holding the ``SYSTEM_ADMIN`` preset (R4-6).

    Active means the Django user is active; an inactive user's grant admits
    nobody, because ``can()`` is never reached for a user who cannot log in.
    A single-action platform grant does not count: the door needs a full
    system admin.
    """
    return (
        Grant.objects.filter(preset="SYSTEM_ADMIN", user__is_active=True)
        .values("user_id")
        .distinct()
        .count()
    )


def _admin_area_guard(
    before: Dict[Tuple[str, str], str], after: Dict[Tuple[str, str], str]
):
    """Refuse turning the platform ``admin`` area *on* without two system admins.

    Judged on the state the change would leave, in the same transaction
    (R4-6): the Django admin would lock everybody out if it went on with fewer
    than two ``SYSTEM_ADMIN`` grants. Only the transition to *on* is checked;
    an unrelated rollout never fails because a grant was revoked meanwhile.
    """
    turning_on = after.get(ADMIN_AREA, OFF) == ON and before.get(ADMIN_AREA, OFF) != ON
    if not turning_on:
        return
    count = active_system_admins()
    if count < 2:
        raise RolloutError(
            "the platform admin area needs two active SYSTEM_ADMIN grants "
            f"before it can be switched on (found {count})"
        )


@transaction.atomic
def apply_rollout(
    rows: List[LeagueRollout], mode: str, by: Any = None
) -> List[LeagueRollout]:
    """Set ``mode`` on ``rows`` as one audited change, checked once.

    Refuses, changing nothing, to put ``scoring``, ``rosters`` or ``misc`` below
    *on* where ``team-accounts`` is *on* (or to turn ``team-accounts`` on before
    they are): ``retire_team_accounts --reactivate`` comes first. The check sees
    the whole change, so a bulk go-live or rollback is judged by its end state.
    """
    # lock the table's rows so two concurrent changes cannot both pass the check
    current = list(LeagueRollout.objects.select_for_update())
    by_pk = {r.pk: r for r in current}
    if any(r.pk not in by_pk for r in rows):
        raise RolloutError("a rollout row was deleted meanwhile: reload and retry")
    changing = [by_pk[r.pk] for r in rows if by_pk[r.pk].mode != mode]
    before = {(r.scope_key, r.area): r.mode for r in current}
    after = dict(before)
    after.update({(r.scope_key, r.area): mode for r in changing})
    worse = _violations(after) - _violations(before)
    if worse:
        raise RolloutError(
            "team-accounts is on: run retire_team_accounts --reactivate first "
            f"({', '.join(sorted(worse))})"
        )
    _admin_area_guard(before, after)
    for row in changing:
        RolloutAudit.objects.create(
            actor=by,
            scope_key=row.scope_key,
            area=row.area,
            old_mode=row.mode,
            new_mode=mode,
        )
        row.mode, row.updated_by = mode, by
        row.save()
    return changing


def set_rollout(
    *, league: LeagueArg, area: str, mode: str, by: Any = None
) -> List[LeagueRollout]:
    """Set ``mode`` for a league (or ``"all"`` / the platform) and area (or ``"all"``).

    Audited (``RolloutAudit``), effective on the next request. ``area="all"``
    covers the go-live areas and leaves ``team-accounts`` alone (changed next
    to ``retire_team_accounts``, R4-4); with ``mode="on"`` it also leaves the
    platform ``admin`` area alone (needs its two system admins first, R4-6).
    ``league="all"`` covers every league and the platform rows.
    """
    if mode not in MODES:
        raise RolloutError(f"unknown mode {mode!r}")
    if area != "all" and area not in catalogue.AREAS:
        raise RolloutError(f"unknown area {area!r}")
    rows = _select(league, area, mode)
    if not rows:
        raise RolloutError("no rollout row matches")
    return apply_rollout(rows, mode, by)
