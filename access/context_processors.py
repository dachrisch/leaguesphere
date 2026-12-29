"""Template context for the authorization kernel (R1-5).

``authz`` puts the request's actor and active league into every template as
``authz_actor`` and ``authz_league`` (the league's id or ``None``), lazily: a
page that never reads them costs nothing. Decisions go through ``{% can %}``,
not through these values. Not listed in ``TEMPLATES`` yet: the first page that
needs it (R6) adds it there.
"""

from django.utils.functional import SimpleLazyObject

from core.authz.views import actor_for


def authz(request):
    return {
        "authz_actor": SimpleLazyObject(lambda: actor_for(request)[0]),
        "authz_league": SimpleLazyObject(lambda: actor_for(request)[1]),
    }


def impersonation(request):
    """F5 (#3476): the view-as banner data, read from the session (no query).

    ``impersonation`` is ``None`` normally; during a view-as session a dict
    with the admin's username (shown in the banner's "Zurück zu …" button).
    """
    from django.conf import settings

    from access.impersonation import SESSION_KEY

    if not getattr(settings, "AUTHZ_CONTEXT", False):
        return {"impersonation": None}
    session = getattr(request, "session", None)
    state = session.get(SESSION_KEY) if session is not None else None
    if not isinstance(state, dict):
        return {"impersonation": None}
    return {
        "impersonation": {
            "admin_username": str(state.get("admin_username") or ""),
            "admin_id": state.get("admin_id"),
        }
    }
