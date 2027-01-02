"""Who may see which officials' personal data (R5-3, D12, R37).

Officials' records carry no tenant key (requirements, tenant-key matrix:
"scope by assignment"), so the rule is the **assignment**: a referee sees their
own signup, the officials department sees every league's, a league admin the
signups of their own league's gamedays. That is the requirements' matrix row
"sign up as official, read own assignments": ``o`` for the referee, ``✓`` for
the league and system admins, ``-`` for everyone else.

The switch is the ``visibility`` area (D33, plan 2.1 phase 7: "drafts, rosters,
pass checks, officials' data and private templates"). ``mode_for`` keys its
lookup off a catalogue action, and ``access.actions.ACTION_AREA`` maps
``gameday.read_draft`` to ``visibility``; a test pins that mapping, as R5-2
does, so moving the catalogue action fails the suite instead of silently
gating nothing.

Import direction: this module imports ``core.authz`` and the officials'
identity helper, never ``access``; the grants come through ``scopes_for``.
"""

from typing import FrozenSet

from django.db.models import Q

from core.authz import OFF, ON, SHADOW, Actor, mode_for, scopes_for, shadow_compare
from gamedays.permissions import authz_actor
from officials.identity import acting_official_id

# The ``visibility`` area's canonical action (R5-2/R5-3, D12).
VISIBILITY_ACTION = "gameday.read_draft"

# Platform-scope readers of every official: the officials department
# (``OFFICIALS_COORDINATOR``, D13/D38) and ``SYSTEM_ADMIN``. ``officials.manage``
# is platform-wide (its area is ``officials-dept``); ``officials.read_unmasked``
# is the action behind "sees official names everywhere".
DEPARTMENT_ACTIONS = ("officials.manage", "officials.read_unmasked")
# A league's readers of its gamedays' signups: its admin's ``officials.assign``
# (which is what removing a signup needs, D30) and the league's name readers.
LEAGUE_ACTIONS = ("officials.assign", "officials.read_unmasked")


def signup_actor(request) -> Actor:
    """The request's actor with its acting official (D16).

    A Django request's actor carries the Moodle session's official only through
    ``access.middleware`` (``AUTHZ_CONTEXT``); with it off the acting official
    comes from ``officials.identity`` (the session, and ``Official.user`` with
    the link flag on), shared with the request's actor so the rollout and grant
    caches stay one load per request.
    """
    actor = authz_actor(request)
    if actor.official_id is not None:
        return actor
    official_id = acting_official_id(request)
    if official_id is None:
        return actor
    return Actor(user=actor.user, official_id=official_id, cache=actor.cache)


def may_see_every_signup(actor: Actor) -> bool:
    """The officials department: every league's signups (D13, D38)."""
    if not actor.is_user:
        return False
    return any(scopes_for(actor, action).platform for action in DEPARTMENT_ACTIONS)


def signup_league_ids(actor: Actor) -> FrozenSet[int]:
    """The leagues whose gameday signups the actor may see (its admin)."""
    if not actor.is_user:
        return frozenset()
    leagues = set()
    for action in LEAGUE_ACTIONS:
        leagues |= scopes_for(actor, action).league_ids
    return frozenset(leagues)


def signup_association_ids(actor: Actor) -> FrozenSet[int]:
    """The associations whose gameday signups the actor may see."""
    if not actor.is_user:
        return frozenset()
    associations = set()
    for action in DEPARTMENT_ACTIONS:
        associations |= scopes_for(actor, action).association_ids
    return frozenset(associations)


def signup_q(actor: Actor) -> Q:
    """The signups ``actor`` may see, as a ``Query`` (R5-3, R49).

    Own official, else the department's everything, else its own league's
    gamedays. A signup of another league is invisible, so a list scoped by this
    ``Q`` returns empty rows rather than a refusal.
    """
    if may_see_every_signup(actor):
        return Q()
    visible = Q(pk__in=[])
    if actor.official_id is not None:
        visible |= Q(official_id=actor.official_id)
    leagues = signup_league_ids(actor)
    if leagues:
        visible |= Q(gameday__league_id__in=sorted(leagues))
    associations = signup_association_ids(actor)
    if associations:
        ids = sorted(associations)
        visible |= (
            Q(gameday__league__association_id__in=ids)
            | Q(gameday__gameinfo__gameresult__team__club__association_id__in=ids)
            | Q(
                gameday__gameinfo__gameresult__team__is_sg=True,
                gameday__gameinfo__gameresult__team__sg_clubs__association_id__in=ids,
            )
        )
    return visible


def _mode(actor: Actor, league_id) -> str:
    """The ``visibility`` mode of one gameday's league (D33)."""
    return mode_for(actor, VISIBILITY_ACTION, None, league_id)


def _visible_pairs(actor: Actor, gameday_ids) -> set:
    """``{(gameday_id, official_id)}`` the actor may see: one query."""
    from officials.models import OfficialGamedaySignup

    rows = (
        OfficialGamedaySignup.objects.filter(gameday_id__in=list(gameday_ids))
        .visible_to(actor)
        .values_list("gameday_id", "official_id")
    )
    return set(rows)


def visible_signup_names(rows, data, actor: Actor):
    """Keep only the signed-up officials each list row's actor may see (R5-3).

    ``rows`` are the values behind the serialized ``data`` (each with ``pk``
    and ``league_id``), in the same order. Per league of the page the rollout
    mode decides: *off* keeps today's list, *on* filters the badges, *shadow*
    keeps them and records the comparison for the R43 evidence.

    The gameday's count and limit stay: they are the fullness of the page, not
    personal data (``has_signed_up`` is the actor's own signup). One query,
    only when a league of the page is not *off*: the visible signups of the
    page. An anonymous actor (the page needs a Moodle session; a caller that
    has none) pays nothing and gets today's list.
    """
    if actor.is_anonymous:
        return data
    modes = {}
    for row in rows:
        league_id = row["league_id"]
        if league_id not in modes:
            modes[league_id] = _mode(actor, league_id)
    if all(mode == OFF for mode in modes.values()):
        return data
    from gamedays.models import Gameday

    visible = _visible_pairs(actor, [row["pk"] for row in rows])
    for row, entry in zip(rows, data):
        league_id = row["league_id"]
        mode = modes[league_id]
        if mode == ON:
            entry["officials"] = [
                official
                for official in entry["officials"]
                if (int(row["pk"]), official["pk"]) in visible
            ]
        elif mode == SHADOW:
            gameday = Gameday(pk=int(row["pk"]), league_id=league_id)
            for official in entry["officials"]:
                shadow_compare(
                    actor,
                    VISIBILITY_ACTION,
                    gameday,
                    league_id,
                    True,  # today: every signed-up official is listed
                    (int(row["pk"]), official["pk"]) in visible,
                )
    return data
