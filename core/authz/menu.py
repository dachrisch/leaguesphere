"""Permission-driven menu entries (R6-3, R63).

A menu entry that used to read ``is_staff``/``is_superuser`` asks the rollout
switch with today's condition as the ``legacy`` thunk: while the relevant area
is *off* the answer is exactly today's, so the menus render byte-identically.
Once the area is *on*, the kernel decides for the active tenant.

A menu is cosmetic (R60: the server is authoritative), so *shadow* also keeps
the legacy answer and records nothing: the page the entry opens runs its own
authoritative comparison, and a menu must not add decisions to the R43
evidence. It is inert while ``AUTHZ_CONTEXT`` is off (the switcher's flag), so
a dark build is byte- and query-identical.

A menu has no object, so an entry answers "may the actor do this anywhere the
page is scoped to": a platform grant or a team grant counts anywhere, a league
grant only in the active league (D19) — otherwise a league admin of A would see
B's entries and land on a 403. Anonymous actors pay no rollout lookup.
"""

import logging

from django.conf import settings

from core.authz.port import ON, can, mode_for, scopes_for
from core.authz.views import actor_for

logger = logging.getLogger("authz.menu")

_UNSET = object()


def _pk(value):
    return getattr(value, "pk", value)


def _kernel_allows(actor, action, obj, league) -> bool:
    """The kernel's answer for a no-object menu check."""
    if can(actor, action, obj, league):
        return True
    if obj is None:
        scopes = scopes_for(actor, action)
        # A platform/team grant counts anywhere: a team-scoped action is the
        # same in every league. A league grant counts only in the active league
        # (D19); the page the entry opens decides on its own object anyway.
        if scopes.platform or scopes.team_ids:
            return True
        return league is not None and _pk(league) in scopes.league_ids
    return False


def menu_can(request, action, *, legacy, obj=None, league=_UNSET) -> bool:
    """May this menu entry show? (``legacy``: today's condition.)

    ``league`` defaults to the request's active league (the switcher's tenant);
    pass an object on a page that names one. A failed switch lookup or decision
    is the legacy answer, so a menu can never break a page.
    """
    if request is None or not getattr(settings, "AUTHZ_CONTEXT", False):
        return bool(legacy())
    try:
        actor, active = actor_for(request)
    except Exception:  # a menu must never break a page
        logger.exception("authz menu actor failed action=%s", action)
        return bool(legacy())
    if actor.is_anonymous:
        return bool(legacy())
    if league is _UNSET:
        league = active
    try:
        if mode_for(actor, action, obj, league) == ON:
            return _kernel_allows(actor, action, obj, league)
    except Exception:  # a failed lookup or decision is *off*: the legacy answer
        logger.exception("authz menu decision failed action=%s", action)
        return bool(legacy())
    return bool(legacy())
