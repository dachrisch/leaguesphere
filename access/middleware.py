"""Request actor and active league for ``core.authz`` (R1-7; R13, R14, R17).

``AuthzContextMiddleware`` builds the request's ``Actor`` from ``request.user``
and the Moodle session's acting official (D16), resolves the active league from
the URL kwarg ``league_slug`` or the session's ``active_league`` (R13), and sets
the ``core.authz`` context for the rest of the request. ``authz_scope`` resets
it in ``finally``, also when the view raises (R17).

The actor is only provisional for the API: DRF authenticates Knox tokens inside
the view, so a token request reaches this middleware as anonymous.
``core.authz.drf`` rebuilds the actor after authentication, and decides there
whether the ``X-LeagueSphere-League`` header applies (token requests only); this
middleware only resolves the header's slug, because ``core`` imports no models.

It never calls ``restore_moodle_session``: that rotates the remember-me cookie,
which only the self-service entry views may do (they write the new cookie back);
parallel scorecard requests would otherwise race on the rotation.

The provisional actor comes from the session cookie alone. DRF views are
CSRF-exempt, so it must never authorize an API request: ``core.authz.drf``
replaces it, and keeps the session's official only when a CSRF-checked
authenticator admitted that session.

An unknown ``league_slug`` is a 404 raised here, before any view: on an API
route that is Django's HTML 404, not DRF's JSON one. A streaming response's
iterator runs after the scope closed, so it sees the anonymous actor (it fails
closed; the only stream, the liveticker, is public).

Inert unless ``settings.AUTHZ_CONTEXT`` is true (the flag goes in R7-2). Query
budget: one league lookup when a URL kwarg or a token request's header names a
slug (one query for both), and the session, which a view that never reads
``request.user`` would not have loaded otherwise.
"""

from typing import Optional

from django.conf import settings
from django.http import Http404
from django.urls import Resolver404, resolve

from core.authz import Actor, authz_scope
from core.authz.sources import (
    HEADER,
    REQUEST_ATTR,
    SESSION_KEY,
    URL_KWARG,
    LeagueSources,
)
from gamedays.models import League
from officials.identity import acting_official_id


def authz_context_enabled() -> bool:
    return bool(getattr(settings, "AUTHZ_CONTEXT", False))


def provisional_actor(request) -> Actor:
    """The actor of a (Django) request: its user and its acting official.

    ``request.user`` stays lazy: the actor reads it only when a rule asks.
    """
    official_id = acting_official_id(request) if hasattr(request, "session") else None
    return Actor(user=getattr(request, "user", None), official_id=official_id)


def _url_slug(request) -> Optional[str]:
    try:
        match = resolve(request.path_info, getattr(request, "urlconf", None))
    except Resolver404:
        return None
    return match.kwargs.get(URL_KWARG) or None


def _session_league(request) -> Optional[int]:
    if not hasattr(request, "session"):
        return None
    value = request.session.get(SESSION_KEY)
    # only an int the switcher wrote; anything else is no source
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def league_sources(request) -> LeagueSources:
    """Resolve every source of the request's league. An unknown URL slug is a 404."""
    url_slug = _url_slug(request)
    header_slug = None
    # knox compares the keyword case-insensitively: `token ...` is a token too
    if request.META.get("HTTP_AUTHORIZATION", "").lower().startswith("token "):
        # the header counts only on token requests: skip the lookup otherwise
        header_slug = request.META.get(HEADER, "").strip() or None
    slugs = {slug for slug in (url_slug, header_slug) if slug}
    ids = (
        dict(League.objects.filter(slug__in=slugs).values_list("slug", "pk"))
        if slugs
        else {}
    )
    if url_slug and url_slug not in ids:
        raise Http404("unknown league")
    return LeagueSources(
        url=ids.get(url_slug),
        url_slug=url_slug,
        header=ids.get(header_slug),
        header_slug=header_slug,
        session=_session_league(request),
    )


class AuthzContextMiddleware:
    """Set the ``core.authz`` actor and active league for the request."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not authz_context_enabled():
            return self.get_response(request)
        sources = league_sources(request)
        setattr(request, REQUEST_ATTR, sources)
        # a plain request is never token-authenticated: the header waits for DRF
        with authz_scope(provisional_actor(request), sources.league(token=False)):
            return self.get_response(request)
