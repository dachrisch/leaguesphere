from contextlib import contextmanager
from copy import copy
from types import SimpleNamespace

from django.db import transaction
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission, SAFE_METHODS
from rest_framework.request import Request

from core.authz import Actor, audit_write, decide, write_audit_applies
from core.authz.drf import request_actor
from core.authz.views import actor_for
from gamedays.models import Gameday, League
from gamedays.service.draft_visibility import MayCreateGameday


def user_actor(user) -> Actor:
    """The actor for service code that only has the user (home, chat agent).

    Kept on the user object, which lives as long as its request, so every
    check in that request shares one rollout and grant cache.
    """
    actor = getattr(user, "_authz_actor", None)
    if actor is None:
        actor = Actor(user=user)
        user._authz_actor = actor
    return actor


def authz_actor(request) -> Actor:
    """The actor ``decide()`` gets at a legacy choke point (R2-5), once per request.

    A DRF request: the actor its authentication produced (a Knox token's user,
    the CSRF-checked Moodle official), or the one ``CanPermission`` already
    bound. A Django request: the view adapter's (``core.authz.views``). One
    actor per request keeps the rollout rows and grants to one query each.
    """
    if not isinstance(request, Request):
        return _remember_on_user(request, actor_for(request)[0])
    bound = getattr(request, "_authz_drf_bound", None)
    if bound is not None:
        actor = bound[0]
    else:
        actor = getattr(request, "_authz_actor", None)
        if actor is None:
            if hasattr(request, "_authenticator"):
                actor = request_actor(request)
            else:
                # not authenticated by a view (a direct call): asking DRF for the
                # authenticator would authenticate again and reset ``request.user``
                actor = Actor(user=getattr(request, "_user", None))
            request._authz_actor = actor
    return _remember_on_user(request, actor)


def _remember_on_user(request, actor):
    """Let ``draft_visibility._actor(user)`` reuse this request's actor.

    The legacy read helpers take ``request.user``; the draft rule persists the
    actor there, so the ETag, a view adapter and those helpers share one
    rollout/grant cache per request. Read ``_user`` directly: touching
    ``request.user`` on an unauthenticated DRF request would run ``_authenticate()``.
    A caveat: a user object that outlives the request would keep the actor (and
    its caches), so this relies on ``request.user`` being per-request, as Django
    and DRF build it.
    """
    if not hasattr(request, "_user"):
        return actor
    user = request._user
    if user is not None and getattr(user, "is_authenticated", False):
        user._authz_actor = actor
    return actor


def gameday_of(obj):
    """The gameday of a gameday, a game, or a row of a game (crew, result)."""
    if isinstance(obj, Gameday):
        return obj
    gameday = getattr(obj, "gameday", None)
    if gameday is None:
        gameinfo = getattr(obj, "gameinfo", None)
        if gameinfo is not None:
            gameday = getattr(gameinfo, "gameday", None)
    return gameday


def is_staff_or_author(user, gameday) -> bool:
    """The legacy gameday write rule: staff, or the gameday's author."""
    return user.is_staff or gameday.author == user


class GamedayOwnerOrStaff(BasePermission):
    """The legacy rule of ``gameday.edit`` (R3-2): ``CanPermission``'s ``legacy``.

    Decides nothing through the switch itself: ``CanPermission("gameday.edit",
    legacy=GamedayOwnerOrStaff)`` is the one ``decide()`` per request.

    - SAFE_METHODS: allowed
    - Other methods: authenticated AND (staff OR the author of the object's
      gameday, for a gameday or a row linked to one through ``gameday`` or
      ``gameinfo.gameday``); an object without a gameday is refused.
    """

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return request.user.is_authenticated

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return True
        gameday = gameday_of(obj)
        return gameday is not None and is_staff_or_author(request.user, gameday)


class MayCreateGamedayLegacy(MayCreateGameday):
    """The legacy rule of ``gameday.create`` (D15): signed in, staff or an author."""

    def has_permission(self, request, view):
        return request.user.is_authenticated and super().has_permission(request, view)


# The literal refusal of the routes that checked the owner inside the view.
INLINE_REFUSAL = "You do not have permission to perform this action."


def legacy_message(permission, message=PermissionDenied.default_detail):
    """Keep the legacy refusal text on a converted route.

    ``CanPermission`` refuses with the shared ``REFUSED_DETAIL``; these routes
    answered with DRF's default detail (or the legacy class's own) before, and
    with every area *off* the response must not change (zero equivalence
    diffs). R7 drops it with the legacy rules.
    """
    permission.message = message
    return permission


@contextmanager
def audited_write(request, action, obj=None, *, league=None):
    """``with audited_write(request, action, obj) as write:`` -- the write and
    its audit row (D5) commit together.

    A write that creates its object passes ``league`` (where it goes) instead
    of ``obj`` and sets ``write.obj`` inside the block. A write that moves the
    object to another league passes that ``league`` too: it is recorded in the
    league it leaves (a copy taken before the write) and the one it enters.
    The audit is handed over only when the block finishes without an
    exception. While the write can never be audited (its leagues *off*, the
    actor no ``SYSTEM_ADMIN``) no transaction is opened, so the write runs as
    before; asking costs no query in *off*.
    """
    actor = authz_actor(request)
    before = copy(obj) if obj is not None else None
    # ``write.atomic``: the block runs in the transaction opened for the audit
    write = SimpleNamespace(obj=obj, atomic=False)
    applies = (obj is not None and write_audit_applies(actor, action, obj)) or (
        league is not None and write_audit_applies(actor, action, None, league)
    )
    if not applies:
        yield write
        return
    with transaction.atomic():
        write.atomic = True
        yield write
        if before is not None:
            audit_write(actor, action, before)
        if league is not None:
            audit_write(actor, action, write.obj)


def target_league_allowed(request, action, league_id, current_league_id=None):
    """A write that puts a gameday into ``league_id`` (create, or a move away
    from ``current_league_id``) also needs ``action`` there (R3-2).

    Decided on the target league's own switch; the legacy answer is ``True``:
    the request's own check already applied the old rule, which has no league.
    Costs nothing while that league is *off* (the rollout rows are cached).
    """
    if league_id is None or league_id == current_league_id:
        return True
    return decide(
        authz_actor(request),
        action,
        League(pk=league_id),
        legacy=lambda: True,
    )


class IsAuthenticatedOrGamedayOwnerOrStaff(BasePermission):
    """
    Permission for objects linked through a `gameday` ForeignKey
    (e.g. Gameinfo, GameOfficial, Gameresult).

    - SAFE_METHODS: AllowAny
    - Other methods: requires authentication AND
      (user.is_staff OR obj.gameday.author == user)

    Handles both direct `.gameday` FK and indirect `.gameinfo.gameday` FK.
    """

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return request.user.is_authenticated

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return True

        gameday = gameday_of(obj)
        if gameday is None:
            return False

        return decide(
            authz_actor(request),
            "gameday.edit",
            gameday,
            legacy=lambda: is_staff_or_author(request.user, gameday),
        )
