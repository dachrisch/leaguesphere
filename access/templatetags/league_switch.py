"""The league switcher in the site header and the SPA boot payload (R6-2).

``{% league_switcher as switcher %}`` gives ``{"leagues": [...], "active_name"}``
for the header, or ``None`` when it shows no switcher. ``{% league_boot as boot %}`` gives the boot
payload ``{"league": <active slug or null>, "user": <id or null>}`` that
``includes/league_boot.html`` writes as ``json_script`` for an SPA (R59), which
keys its caches by both (R61).

Both are inert while ``AUTHZ_CONTEXT`` is off: no query, no switcher, an empty
payload. The header renders on every page, so with the flag on the switcher
first reads the rollout switches (one query, cached for the request) and stops
unless some league has an area *on*; only then the grants and one UNION query.
While every area is *off* or *shadow* (the test weekend) nobody sees it.
"""

from typing import Dict, Optional, Set

from django import template
from django.conf import settings

from access.service.rollout import modes_for
from access.views.switch import member_leagues
from core.authz import ON
from core.authz.views import actor_for

register = template.Library()

_LEAGUE_PREFIX = "league:"


def _enabled(request) -> bool:
    return request is not None and bool(getattr(settings, "AUTHZ_CONTEXT", False))


def _leagues_with_an_area_on(actor) -> Set[int]:
    return {
        int(scope_key[len(_LEAGUE_PREFIX) :])
        for (scope_key, _area), mode in modes_for(actor).items()
        if mode == ON and scope_key.startswith(_LEAGUE_PREFIX)
    }


@register.simple_tag(takes_context=True)
def league_switcher(context) -> Optional[Dict]:
    """The leagues to offer (sorted by name) and the active one's name, or ``None``."""
    request = context.get("request")
    user = getattr(request, "user", None)  # an error page may come before auth
    if not _enabled(request) or user is None or not user.is_authenticated:
        return None
    actor, active = actor_for(request)
    switched_on = _leagues_with_an_area_on(actor)
    if not switched_on:
        return None
    members, _ = member_leagues(actor)
    if len(members) < 2 or not switched_on & set(members):
        return None
    leagues = [
        {"slug": slug, "name": name, "active": pk == active}
        for pk, (slug, name) in sorted(members.items(), key=lambda kv: kv[1][1])
    ]
    active_name = members[active][1] if active in members else None
    return {"leagues": leagues, "active_name": active_name}


@register.simple_tag(takes_context=True)
def member_league_slugs(context) -> frozenset:
    """The slugs of the leagues the signed-in actor may switch to.

    Empty while ``AUTHZ_CONTEXT`` is off, for anonymous requests and for an
    error page rendered before authentication ran. The set is what
    ``SwitchLeagueView`` itself accepts, so a caller can render a switch form
    only where it will succeed.
    """
    request = context.get("request")
    user = getattr(request, "user", None)
    if not _enabled(request) or user is None or not user.is_authenticated:
        return frozenset()
    actor, _active = actor_for(request)
    members, _world = member_leagues(actor)
    return frozenset(slug for slug, _name in members.values())


@register.simple_tag(takes_context=True)
def league_boot(context) -> Dict:
    """``{"league": slug or None, "user": id or None}`` for an SPA's boot."""
    request = context.get("request")
    if not _enabled(request):
        return {"league": None, "user": None}
    from gamedays.models import League

    actor, active = actor_for(request)
    slug = None
    if active is not None:
        slug = League.objects.filter(pk=active).values_list("slug", flat=True).first()
    return {"league": slug, "user": actor.user_id}
