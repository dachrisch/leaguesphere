"""Implement ``core.authz.port.holders_of`` for the access kernel.

*On*: the active users whose grants hold the action at the scope of ``obj`` or
``league`` (for a team, its current leagues; for a gameday, its league). Only
grants at that scope count: a team manager does not decide a league-level
request. If nobody closer holds it, active system admins are told instead, the
same escalation as ``access.service.requests.approvers_for``. *Off* and
*shadow* return the caller's legacy queryset, so no existing behaviour changes
before a rollout switch is turned on.
"""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db.models import Q

from access import actions as catalogue
from access import predicates
from access.models import Grant
from core.authz import Actor, ON, mode_for

SYSTEM_ADMIN = "SYSTEM_ADMIN"


def _presets_with_action(action: str):
    return tuple(
        key for key, preset in catalogue.PRESETS.items() if action in preset.actions
    )


def _scope_leagues(obj, league):
    lookup = Actor()
    return predicates.league_ids_of(lookup, obj, league if obj is None else None)


def _closer_holders(action: str, league_ids) -> list:
    if not league_ids:
        return []
    presets = [p for p in _presets_with_action(action) if p != SYSTEM_ADMIN]
    query = Q(action=action)
    if presets:
        query |= Q(preset__in=presets)
    rows = (
        Grant.objects.filter(query, league_id__in=league_ids, user__is_active=True)
        .values_list("user_id", flat=True)
        .distinct()
    )
    return list(rows)


def _system_admins(action: str):
    presets = [p for p in _presets_with_action(action) if p == SYSTEM_ADMIN]
    if not presets:
        return []
    return list(
        Grant.objects.filter(preset__in=presets, user__is_active=True)
        .values_list("user_id", flat=True)
        .distinct()
    )


def holders_of(action: str, obj=None, league=None, *, legacy):
    """See ``core.authz.port.holders_of``; returns a ``User`` queryset."""
    mode = mode_for(Actor(), action, obj, league)
    if mode != ON:
        return legacy()
    users = get_user_model()
    league_ids = _scope_leagues(obj, league)
    ids = _closer_holders(action, league_ids)
    if not ids:
        ids = _system_admins(action)
    return users.objects.filter(pk__in=ids, is_active=True).order_by("username")
