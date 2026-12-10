from django.contrib.auth.models import User
from rest_framework.permissions import BasePermission, SAFE_METHODS
from rest_framework.request import Request

from core.authz import Actor, decide
from core.authz.drf import request_actor
from core.authz.views import actor_for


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
        return actor_for(request)[0]
    bound = getattr(request, "_authz_drf_bound", None)
    if bound is not None:
        return bound[0]
    actor = getattr(request, "_authz_actor", None)
    if actor is None:
        if hasattr(request, "_authenticator"):
            actor = request_actor(request)
        else:
            # not authenticated by a view (a direct call): asking DRF for the
            # authenticator would authenticate again and reset ``request.user``
            actor = Actor(user=getattr(request, "_user", None))
        request._authz_actor = actor
    return actor


class IsAuthenticatedOrOwnerOrStaff(BasePermission):
    """
    Permission for objects with a direct `author` ForeignKey (e.g. Gameday).

    - SAFE_METHODS (GET, HEAD, OPTIONS): AllowAny
    - Other methods: requires authentication AND (user.is_staff OR obj.author == user)
    """

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return request.user.is_authenticated

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return True
        return decide(
            authz_actor(request),
            "gameday.edit",
            obj,
            legacy=lambda: request.user.is_staff or obj.author == request.user,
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

        gameday = getattr(obj, "gameday", None)
        if gameday is None:
            gameinfo = getattr(obj, "gameinfo", None)
            if gameinfo is not None:
                gameday = getattr(gameinfo, "gameday", None)

        if gameday is None:
            return False

        return decide(
            authz_actor(request),
            "gameday.edit",
            gameday,
            legacy=lambda: request.user.is_staff or gameday.author == request.user,
        )
