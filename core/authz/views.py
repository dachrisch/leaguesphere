"""Django view adapter for the authorization kernel (R1-5, R31).

``CanRequiredMixin`` declares a class-based view's action and refuses the
request unless ``core.authz.adapters.check`` allows it. ``actor_for`` gives the
request's actor to the view, the ``{% can %}`` tag and the context processor:
the one ``access.middleware`` set, or, with the ``AUTHZ_CONTEXT`` flag off, one
built from ``request.user`` and kept on the request (so its grant cache lives
for the request).
"""

import logging
from functools import partial, wraps
from typing import Any, Optional, Tuple

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import (
    ObjectDoesNotExist,
    PermissionDenied,
    ValidationError,
)
from django.http import Http404
from django.utils.functional import SimpleLazyObject

from core.authz.actor import Actor
from core.authz.adapters import check
from core.authz.context import active_league, current_actor
from core.authz.errors import REFUSED_DETAIL
from core.authz.port import ON, mode_for
from core.authz.sources import REQUEST_ATTR

logger = logging.getLogger("authz.audit")

# The request attribute that holds a refusal's ``{action, scope}`` (R4-7), for
# the 403 page's "Request access" (R6-6).
REFUSAL_ATTR = "authz_refusal"
PEOPLE = "people.manage"


def refusal_scope(obj: Any, league: Any = None) -> Optional[str]:
    """The scope to ask for after a refusal on ``obj``: ``club:<id>`` for a
    club, ``team:<id>`` for a team, ``league:<id>`` for a league or anything
    with one (a gameday, a game through its gameday), else the given league;
    ``None`` when there is none. Read by model label and attributes: ``core``
    imports no app."""
    if obj is not None:
        label = getattr(getattr(obj, "_meta", None), "label", "")
        if label == "gamedays.Club":
            return f"club:{obj.pk}"
        if label == "gamedays.Team":
            return f"team:{obj.pk}"
        if label == "gamedays.League":
            return f"league:{obj.pk}"
        league_id = getattr(obj, "league_id", None)
        if league_id is None:
            league_id = getattr(getattr(obj, "gameday", None), "league_id", None)
        if league_id is not None:
            return f"league:{league_id}"
        return None
    if league is not None:
        return f"league:{getattr(league, 'pk', league)}"
    return None


def refusal(actor: Actor, action: str, obj: Any = None, league: Any = None):
    """``{"action", "scope"}`` for a refused signed-in actor, or ``None``.

    Only with ``AUTHZ_CONTEXT`` on (D49) and where the object's ``people``
    area is *on* (R4-7, D34): the payload
    offers an access request, which does not exist while the area is *off*
    or in *shadow*, so a refusal looks as it does today there. A request on
    an unknown object never gets this far (404 first).
    """
    if actor.is_anonymous or not getattr(settings, "AUTHZ_CONTEXT", False):
        # requests need the request context (D49): without it, no lookup at all
        return None
    # the mode first: while the area is off it costs no lookup of the object
    if mode_for(actor, PEOPLE, obj, league if obj is None else None) != ON:
        return None
    scope = refusal_scope(obj, league)
    return None if scope is None else {"action": action, "scope": scope}


# (actor, action, obj, league, route) -> None: records a refusal (R4-5)
_denial_audit = None


def register_denial_audit(recorder) -> None:
    """Install the denial audit (``access.audit``), or ``None`` to remove it."""
    global _denial_audit
    _denial_audit = recorder


def route_of(request) -> str:
    """The URL pattern the request matched (``api/gamedays/<int:pk>/edit/``),
    else its path: denials are sampled per route (D24), and a path that holds
    an id would make every id a route of its own."""
    match = getattr(request, "resolver_match", None)
    route = getattr(match, "route", None)
    return route if route else getattr(request, "path", "")


# The request attribute that holds the refusals waiting to be recorded.
DENIALS_ATTR = "_authz_denials"


def _http_request(request):
    """The Django request behind a DRF ``Request`` (the middleware sees that one)."""
    return getattr(request, "_request", request)


def record_denial(request, actor: Actor, action: str, obj: Any, league: Any) -> None:
    """Note a refusal of a signed-in actor for the denial audit (R4-5, R47).

    Only with ``AUTHZ_CONTEXT`` on (no lookup at all otherwise). The refusal is
    buffered on the request and written by ``access.middleware`` after the
    response (``flush_denials``), outside the view's transaction, so a refused
    write that rolls back still leaves its denial row. Without a request to
    hold it, it is written at once. The recorder decides whether the kernel
    made the refusal and samples it.
    """
    if _denial_audit is None or actor.is_anonymous:
        return
    if not getattr(settings, "AUTHZ_CONTEXT", False):
        return
    entry = (actor, action, obj, league, route_of(request))
    holder = _http_request(request)
    if holder is None:
        _write(entry)
        return
    pending = getattr(holder, DENIALS_ATTR, None)
    if pending is None:
        pending = []
        setattr(holder, DENIALS_ATTR, pending)
    pending.append(entry)


def _write(entry) -> None:
    try:
        _denial_audit(*entry)
    except Exception:  # an audit failure never changes the response
        logger.exception("authz denial audit failed action=%s", entry[1])


def flush_denials(request) -> bool:
    """Write the refusals buffered on ``request``; ``True`` if there were any."""
    pending = getattr(request, DENIALS_ATTR, None)
    if not pending:
        return False
    setattr(request, DENIALS_ATTR, [])
    for entry in pending:
        if _denial_audit is not None:
            _write(entry)
    return True


def _refuse(request, actor, action, obj, league):
    """Raise the 403, noting the refusal on the request where one is offered."""
    record_denial(request, actor, action, obj, league)
    offered = refusal(actor, action, obj, league)
    if offered is not None:
        setattr(request, REFUSAL_ATTR, offered)
    raise PermissionDenied(REFUSED_DETAIL)


def actor_for(request) -> Tuple[Actor, Optional[int]]:
    """The actor and active league of a Django request."""
    if getattr(request, REQUEST_ATTR, None) is not None:
        return current_actor(), active_league()
    held = getattr(request, "_authz_view_bound", None)
    if held is None:
        held = Actor(user=getattr(request, "user", None)), None
        request._authz_view_bound = held
    return held


class CanRequiredMixin:
    """Refuse the view unless the actor may do ``can_action``.

        ``get_can_object()`` names the object (default: none, for list and create
        pages); it runs before the view, with ``self.kwargs`` set. Define
        ``legacy_check(self) -> bool`` to route the decision through the rollout
        switch (*off* and *shadow* answer with it); without it the kernel decides at
        once, which only a new page may do. An anonymous actor is sent to the login;
        anyone else gets a 403 with the shared ``REFUSED_DETAIL``. An object that
    does not exist (``ObjectDoesNotExist`` from ``get_can_object()``) sends the
    anonymous to the login as well, and is a 404 for anyone else.
    """

    can_action: str = ""
    legacy_check = None

    def get_can_object(self) -> Any:
        return None

    def get_can_league(self, league: Any) -> Any:
        """The league used for the decision; club views override it with ``None``.

        The request's active league is a session/URL preference: a club's
        ``club.manage`` decision is on the Club object itself, so a club
        manager is not refused on their own club while another league is
        selected.
        """
        return league

    def dispatch(self, request, *args, **kwargs):
        actor, league = actor_for(request)
        try:
            obj = self.get_can_object()
        except (ObjectDoesNotExist, Http404, ValueError, ValidationError):
            # .get(), get_object_or_404() and a malformed pk all mean "missing"
            # a missing object answers like a refused one for the anonymous (no
            # oracle, no 500); a signed-in actor gets the 404
            if actor.is_anonymous:
                return redirect_to_login(request.get_full_path())
            raise Http404
        league = self.get_can_league(league)
        if not check(actor, self.can_action, obj, league, self.legacy_check):
            if actor.is_anonymous:
                return redirect_to_login(request.get_full_path())
            _refuse(request, actor, self.can_action, obj, league)
        return super().dispatch(request, *args, **kwargs)


def can_required(action: str, *, legacy, get_object=None, refused=None):
    """Function-view decorator: refuse the view unless the actor may do ``action``.

    The function-view form of ``CanRequiredMixin`` (R3-5); it also sets
    ``view.can_action``, which ``scripts/check_view_actions.py`` reads as the
    view's declaration. All callables take the view's arguments
    ``(request, *args, **kwargs)``:

    - ``legacy``: today's check (a bool), the answer in *off* and *shadow*.
    - ``get_object``: the object decided on (default: none). It is loaded
      lazily, so with the area *off* it is never loaded; a missing object
      (``ObjectDoesNotExist``, ``Http404``) sends the anonymous to the login
      and is a 404 for anyone else.
    - ``refused``: today's refusal response, used whenever the legacy check
      answered (*off*, *shadow*), so turning an area on is the only thing that
      changes a refusal. When the kernel refused, an anonymous actor is sent
      to the login and anyone else gets a 403 with ``REFUSED_DETAIL``.
    """

    def decorate(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            actor, league = actor_for(request)
            missing = []
            obj = None
            if get_object is not None:
                load = partial(get_object, request, *args, **kwargs)

                def loaded():
                    try:
                        return load()
                    except (ObjectDoesNotExist, Http404):
                        missing.append(True)
                        raise

                obj = SimpleLazyObject(loaded)
            answered = []

            def today() -> bool:
                answered.append(True)
                return legacy(request, *args, **kwargs)

            try:
                allowed = check(actor, action, obj, league, today)
            except (ObjectDoesNotExist, Http404):
                if not missing:
                    raise  # the legacy check's own error: today's behaviour
                if actor.is_anonymous:
                    return redirect_to_login(request.get_full_path())
                raise Http404
            if allowed:
                return view(request, *args, **kwargs)
            if answered and refused is not None:
                return refused(request, *args, **kwargs)
            if actor.is_anonymous:
                return redirect_to_login(request.get_full_path())
            _refuse(request, actor, action, obj, league)

        wrapped.can_action = action
        return wrapped

    return decorate
