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
