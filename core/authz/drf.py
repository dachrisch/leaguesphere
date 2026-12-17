"""DRF adapters for the authorization kernel.

**The actor after authentication (R1-7).** DRF authenticates Knox tokens inside
the view (``DEFAULT_AUTHENTICATION_CLASSES``: Knox, then session), so the actor
``access.middleware`` set is anonymous for every SPA call. ``AuthzContextMixin``
rebuilds it in ``APIView.initial()``, right after ``perform_authentication`` and
before any permission runs, and resolves the ``X-LeagueSphere-League`` header,
which counts only on a token-authenticated request (R13). A header that
disagrees with the URL's league is refused with a 403 and audited as
``tenant_source_conflict`` (R14). The rebuilt context is reset when the view
returns or raises.

The mixin follows the middleware's ``AUTHZ_CONTEXT`` flag: with the flag off
there is no context to rebuild.

**The permission (R1-5).** ``CanPermission(action)`` asks the kernel through
``core.authz.adapters.check`` (once per object and request). It reads the
actor and league from the request, not from the context, so it works with the
flag off and without the mixin. See its docstring for the object and legacy
modes.
"""

import logging
from contextlib import ExitStack
from typing import Optional, Tuple

from django.conf import settings
from django.utils.translation import gettext as _
from drf_spectacular.authentication import SessionScheme
from knox.auth import TokenAuthentication as KnoxTokenAuthentication
from rest_framework.authentication import BaseAuthentication, SessionAuthentication
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import BasePermission

from core.authz.actor import Actor
from core.authz.adapters import check
from core.authz.context import authz_scope, current_actor
from core.authz.errors import REFUSED_DETAIL
from core.authz.port import decide
from core.authz.views import record_denial, refusal
from core.authz.sources import (
    NO_SOURCES,
    REQUEST_ATTR,
    SourceConflict,
    UnknownLeague,
)

audit = logging.getLogger("authz.audit")


def request_actor(request) -> Actor:
    """The actor of an authenticated DRF request.

    The user is DRF's (a Knox token's user, the session's user, or anonymous).
    The official comes only from a credential that passed CSRF: the one
    ``OfficialSessionAuthentication`` admitted, or the session's acting official
    when ``SessionAuthentication`` authenticated the same session (it enforces
    CSRF). A token request or an unauthenticated one has no official: DRF views
    are CSRF-exempt, so a cookie alone must never make an actor.
    """
    official_id = getattr(request.auth, "official_id", None)
    if official_id is None and isinstance(
        request.successful_authenticator, SessionAuthentication
    ):
        official_id = current_actor().official_id
    return Actor(user=request.user, official_id=official_id)


_official_authentication: Optional[type] = None


def register_official_authentication(cls: Optional[type]) -> None:
    """Install the Moodle-session authenticator (``access`` does, in ``ready()``),
    or ``None`` to remove it. The last registration wins."""
    global _official_authentication
    _official_authentication = cls


class OfficialAuthentication(BaseAuthentication):
    """A Moodle-only referee's session, for views below ``access`` (R3-4, D16).

    ``gamedays``, ``gameevents`` and ``officials`` may not import ``access``
    (``.importlinter``), where ``OfficialSessionAuthentication`` lives with the
    session lookup. They list this class instead; it hands each call to the
    registered implementation, and authenticates nobody while none is
    registered, so the view then behaves as without it.
    """

    def _delegate(self) -> Optional[BaseAuthentication]:
        cls = _official_authentication
        return cls() if cls is not None else None

    def authenticate(self, request):
        delegate = self._delegate()
        return delegate.authenticate(request) if delegate is not None else None

    def authenticate_header(self, request):
        delegate = self._delegate()
        return delegate.authenticate_header(request) if delegate is not None else None


class OfficialAuthenticationScheme(SessionScheme):
    """OpenAPI: the same session cookie as ``OfficialSessionAuthentication``
    (a name of its own: one name may not stand for two classes)."""

    target_class = OfficialAuthentication
    name = "refereeSessionCookie"


def is_token_request(request) -> bool:
    return isinstance(request.successful_authenticator, KnoxTokenAuthentication)


def request_league(request) -> Optional[int]:
    """The active league once the request is authenticated (R13, R14)."""
    sources = getattr(request._request, REQUEST_ATTR, NO_SOURCES)
    try:
        return sources.league(token=is_token_request(request))
    except UnknownLeague:
        raise NotFound(_("core.authz.unknown_league"))
    except SourceConflict:
        user = request.user
        audit.warning(
            "tenant_source_conflict user=%s url=%s header=%s path=%s",
            getattr(user, "pk", None),
            sources.url_slug,
            sources.header_slug,
            request._request.path,
        )
        raise PermissionDenied(REFUSED_DETAIL)


def bound(request) -> Tuple[Actor, Optional[int]]:
    """The actor and league of an authenticated DRF request, built once per request.

    One actor per request keeps its grant cache: the mixin and every
    permission of the view share it.
    """
    held = getattr(request, "_authz_drf_bound", None)
    if held is None:
        held = request_actor(request), request_league(request)
        request._authz_drf_bound = held
        # the Django request too: access.middleware reads the actor after the
        # view for the denial audit (R4-5)
        request._request._authz_drf_bound = held
    return held


class AuthzContextMixin:
    """``APIView`` mixin: the ``core.authz`` context holds the authenticated actor."""

    def dispatch(self, request, *args, **kwargs):
        self._authz_scope = ExitStack()
        with self._authz_scope:
            return super().dispatch(request, *args, **kwargs)

    def perform_authentication(self, request):
        super().perform_authentication(request)
        if getattr(settings, "AUTHZ_CONTEXT", False):
            self._authz_scope.enter_context(authz_scope(*bound(request)))


# viewset actions that reach an object check (DRF's mixins call get_object())
DETAIL_ACTIONS = frozenset({"retrieve", "update", "partial_update", "destroy"})


def _objectless(view) -> bool:
    """Decide without an object: every viewset action that is not known to
    reach one (list, create, ``detail=False`` and hand-wired custom actions,
    whose ``detail`` is None). A plain ``APIView`` has no action: it reaches an
    object only if it calls ``check_object_permissions()``, so it must not use
    ``per_object`` without one."""
    if not hasattr(view, "action"):
        return False
    if getattr(view, "detail", None) is True:
        return False
    return view.action not in DETAIL_ACTIONS


class CanPermission(BasePermission):
    """DRF permission for one catalogue action: ``CanPermission("game.score")``.

    Listed as an instance in ``permission_classes`` (DRF calls each entry; an
    instance returns itself). Two choices, both explicit:

    - ``per_object=False`` (default): decided in ``has_permission`` without an
      object, for list and create routes. ``per_object=True``: ``has_permission``
      passes and ``has_object_permission`` decides on the object, so the view
      **must** reach ``get_object()``/``check_object_permissions()``; a refusal
      then comes after the lookup (a missing object is a 404 first). A
      viewset's ``list`` and ``create`` never do, so they are decided without an
      object even here, and so is any viewset action not known to reach an
      object (``_objectless``). A plain ``APIView`` or generic view without an
      object must not use ``per_object``, nor may a ``detail=True`` action that
      never calls ``get_object()``: their object check would never run.
    - ``legacy``: the permission class (or composed classes) the view had
      before. Given, the rollout switch decides (``decide()``): *off* and
      *shadow* answer with the legacy class, *on* with the kernel. Without it the
      kernel decides at once, which only a new endpoint may do.

    A refusal carries the shared ``REFUSED_DETAIL``; where the object's
    ``people`` area is *on*, also ``{"action", "scope"}`` so the client can
    offer an access request (R4-7, D34), never for the anonymous (a 401).
    """

    message = REFUSED_DETAIL

    def __init__(self, action: str, *, per_object: bool = False, legacy=None):
        self.action = action
        self.per_object = per_object
        self.legacy = legacy

    def __call__(self):
        return self

    def _legacy(self, ask):
        if self.legacy is None:
            return None
        return lambda: ask(self.legacy())

    def _answer(self, request, actor, allowed: bool, obj, league) -> bool:
        """``allowed``, or a 403 that carries ``{action, scope}`` (R4-7) where
        the ``people`` area offers an access request (``refusal``)."""
        if allowed:
            return True
        record_denial(request, actor, self.action, obj, league)
        offered = refusal(actor, self.action, obj, league)
        if offered is not None:
            # the refusal text stays what this permission says today
            raise PermissionDenied({"detail": self.message, **offered})
        return False

    def has_permission(self, request, view):
        actor, league = bound(request)
        if self.per_object and not _objectless(view):
            if self.legacy is None:
                return True  # has_object_permission decides
            # the legacy class keeps refusing the anonymous here (a 401 stays a
            # 401); anyone else reaches the object check, whose legacy thunk
            # runs this has_permission again while the area is off
            return not actor.is_anonymous or self.legacy().has_permission(request, view)
        legacy = self._legacy(lambda perm: perm.has_permission(request, view))
        allowed = check(actor, self.action, None, league, legacy)
        return self._answer(request, actor, allowed, None, league)

    def has_object_permission(self, request, view, obj):
        actor, league = bound(request)
        if not self.per_object or _objectless(view):
            if self.legacy is None:
                return True  # has_permission decided
            # the legacy class may also judge the object: off and shadow keep
            # that; on, the kernel answers as in has_permission (not memoised,
            # or the memo would hand back the legacy has_permission answer)
            allowed = decide(
                actor,
                self.action,
                None,
                league,
                legacy=lambda: self.legacy().has_object_permission(request, view, obj),
            )
            return self._answer(request, actor, allowed, obj, league)
        legacy = self._legacy(
            lambda perm: perm.has_permission(request, view)
            and perm.has_object_permission(request, view, obj)
        )
        allowed = check(actor, self.action, obj, league, legacy)
        return self._answer(request, actor, allowed, obj, league)
