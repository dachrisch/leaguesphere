"""Django view adapter for the authorization kernel (R1-5, R31).

``CanRequiredMixin`` declares a class-based view's action and refuses the
request unless ``core.authz.adapters.check`` allows it. ``actor_for`` gives the
request's actor to the view, the ``{% can %}`` tag and the context processor:
the one ``access.middleware`` set, or, with the ``AUTHZ_CONTEXT`` flag off, one
built from ``request.user`` and kept on the request (so its grant cache lives
for the request).
"""

from typing import Any, Optional, Tuple

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import (
    ObjectDoesNotExist,
    PermissionDenied,
    ValidationError,
)
from django.http import Http404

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
