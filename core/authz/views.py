"""Django view adapter for the authorization kernel (R1-5, R31).

``CanRequiredMixin`` declares a class-based view's action and refuses the
request unless ``core.authz.adapters.check`` allows it. ``actor_for`` gives the
request's actor to the view, the ``{% can %}`` tag and the context processor:
the one ``access.middleware`` set, or, with the ``AUTHZ_CONTEXT`` flag off, one
built from ``request.user`` and kept on the request (so its grant cache lives
for the request).
"""

from functools import partial, wraps
from typing import Any, Optional, Tuple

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
from core.authz.sources import REQUEST_ATTR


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
        if not check(actor, self.can_action, obj, league, self.legacy_check):
            if actor.is_anonymous:
                return redirect_to_login(request.get_full_path())
            raise PermissionDenied(REFUSED_DETAIL)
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
            raise PermissionDenied(REFUSED_DETAIL)

        wrapped.can_action = action
        return wrapped

    return decorate
