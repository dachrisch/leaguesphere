"""The header's "Mein Zugang" link and the approver badge (R6-6; R70, D34).

``{% access_header as access %}`` gives ``None`` or
``{"my_url", "roles_url", "manage_roles", "inbox_url", "count"}``: the link to
the user's own access page and the roles page for every signed-in user, and
for an approver the requests hub with the total number of open requests they
may act on (access requests, open player transfers and open player changes; 0
hides the badge, not the link). The count is cached per user for a minute (it
may lag a decision by that much).

Inert while ``AUTHZ_CONTEXT`` is off (no query) and while no league's
``people`` area is *on* (the cached rollout rows only, which the league
switcher reads anyway): no page changes before the go-live.

The result is memoized on the request, so the header template and the
navigation catalogue share one access-header computation per request.
"""

from typing import Dict, Optional

from django import template
from django.conf import settings
from django.core.cache import cache
from django.urls import reverse

from access.service import request_hub, requests
from core.authz.views import actor_for

register = template.Library()

COUNT_TTL = 60
_HEADER_CACHE_ATTR = "_ls_access_header"
_UNSET = object()


@register.simple_tag(takes_context=True)
def access_header(context) -> Optional[Dict]:
    request = context.get("request")
    if request is None:
        return None
    cached = getattr(request, _HEADER_CACHE_ATTR, _UNSET)
    if cached is not _UNSET:
        return cached
    result = _compute_access_header(request)
    setattr(request, _HEADER_CACHE_ATTR, result)
    return result


def _compute_access_header(request) -> Optional[Dict]:
    user = getattr(request, "user", None)
    if not getattr(settings, "AUTHZ_CONTEXT", False):
        return None
    if user is None or not user.is_authenticated:
        return None
    actor, _ = actor_for(request)
    if not requests.area_on(actor, None):
        return None
    approver = requests.manages_people(actor)
    result = {
        "my_url": reverse("access-my"),
        "manage_roles": approver,
        "inbox_url": reverse("requests-inbox") if approver else None,
        "count": _count(actor) if approver else 0,
    }
    if approver:
        result["roles_url"] = reverse("access-people")
    from access.impersonation import is_system_admin

    # F5 (#3476): a SYSTEM_ADMIN gets the "view as user" entry; the grant cache
    # is already loaded above (no extra query). The key is only present for a
    # system admin, so the shape stays unchanged for everyone else.
    if is_system_admin(actor):
        result["impersonate_url"] = reverse("access-impersonate")
    return result


def _count(actor) -> int:
    """The approver's open-request total across the three request inboxes,
    cached per user for ``COUNT_TTL`` seconds: the header renders on every
    page, and deciding each request costs queries (a system admin's escalation
    check most)."""
    key = f"requests-inbox-count:{actor.user_id}"
    count = cache.get(key)
    if count is None:
        count = request_hub.counts(actor).total
        cache.set(key, count, COUNT_TTL)
    return count
