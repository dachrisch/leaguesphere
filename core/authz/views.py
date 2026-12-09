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
from django.core.exceptions import PermissionDenied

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
    anyone else gets a 403 with the shared ``REFUSED_DETAIL``.
    """

    can_action: str = ""
    legacy_check = None

    def get_can_object(self) -> Any:
        return None

    def dispatch(self, request, *args, **kwargs):
        actor, league = actor_for(request)
        if not check(
            actor, self.can_action, self.get_can_object(), league, self.legacy_check
        ):
            if actor.is_anonymous:
                return redirect_to_login(request.get_full_path())
            raise PermissionDenied(REFUSED_DETAIL)
        return super().dispatch(request, *args, **kwargs)
