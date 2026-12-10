"""The league switcher (R6-2; R13, R59, R62).

``POST /access/switch-league/`` with ``league=<slug>`` writes the session key
``active_league`` that ``access.middleware`` reads (R1-7); an empty ``league``
removes it. It is the only way to change the session's active league (R62).

POST only: a GET is a 405, and Django's CSRF middleware refuses a POST without
the token, so a link or an image cannot switch anyone's league. The actor must
be signed in and belong to the league (the membership of ``/api/me/leagues/``);
an unknown slug is a 404, a league the actor does not belong to a 403.

A switch changes what every league-scoped answer means, so the response clears
the caches that could hold the old one: ``Clear-Site-Data: "cache"`` drops the
browser's HTTP cache for the site (not its storage, so the offline scorecard
keeps its outbox and app shell), and the redirect reloads the page, which drops
every in-memory cache of the SPAs (the ``ls-client`` permissions module among
them). Caches that outlive a page are keyed by user and league (R61).

``{% league_switcher %}`` (``access.templatetags.league_switch``) decides
whether the header shows the switcher at all: only with ``AUTHZ_CONTEXT`` on,
for a user with more than one league, one of which has an area *on*.
"""

from typing import Dict, Optional, Tuple

from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseRedirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View

from access.api.views import _split, _World
from access.policy import grants_for
from core.authz import Actor
from core.authz.sources import SESSION_KEY
from core.authz.views import actor_for

FIELD = "league"
NEXT = "next"
CLEAR_SITE_DATA = '"cache"'


def member_leagues(actor: Actor, slug: Optional[str] = None) -> Tuple[Dict, _World]:
    """``{league_id: (slug, name)}`` the actor belongs to, as ``/api/me/leagues/``
    counts it: league grants, team grants in the team's current league (D32),
    and every league for ``SYSTEM_ADMIN``. ``slug`` also loads that league, so a
    caller can tell an unknown league from one the actor is not in.

    Two queries at most: the grants (cached on the actor) and one UNION.
    """
    platform, league, team = _split(grants_for(actor))
    system_admin = any(h.preset == "SYSTEM_ADMIN" for h in platform)
    world = _World(
        system_admin,
        {h.league_id for h in league},
        slug,
        {h.team_id for h in team},
    )
    ids = set(world.leagues) if system_admin else {h.league_id for h in league}
    for h in team:
        ids |= world.teams[h.team_id].current_leagues
    members = {
        pk: (world.leagues[pk].slug, world.leagues[pk].name)
        for pk in ids
        if pk in world.leagues
    }
    return members, world


def _next_url(request) -> str:
    target = request.POST.get(NEXT, "")
    if target and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return target
    return "/"


class SwitchLeagueView(LoginRequiredMixin, View):
    """Set or clear the session's active league; POST only."""

    http_method_names = ["post"]
    raise_exception = True  # a signed-out POST is a 403, not a login redirect

    def post(self, request, *args, **kwargs):
        slug = request.POST.get(FIELD, "").strip()
        if slug:
            actor, _ = actor_for(request)
            members, world = member_leagues(actor, slug)
            league_id = world.league_by_slug(slug)
            if league_id is None:
                raise Http404("unknown league")
            if league_id not in members:
                raise PermissionDenied("not a member of this league")
            request.session[SESSION_KEY] = league_id
        else:
            request.session.pop(SESSION_KEY, None)
        response = HttpResponseRedirect(_next_url(request), status=303)
        response["Clear-Site-Data"] = CLEAR_SITE_DATA
        return response
