"""The header's "Mein Zugang" link and the approver badge (R6-6; R70, D34).

``{% access_header as access %}`` gives ``None`` or
``{"my_url", "inbox_url", "count"}``: the link to the user's own access page
for every signed-in user, and for an approver the inbox with the number of
open requests they may decide (0 hides the badge, not the link). The count is
cached per user for a minute (it may lag a decision by that much).

Inert while ``AUTHZ_CONTEXT`` is off (no query) and while no league's
``people`` area is *on* (the cached rollout rows only, which the league
switcher reads anyway): no page changes before the go-live.
"""

from typing import Dict, Optional

from django import template
from django.conf import settings
from django.core.cache import cache
from django.urls import reverse

from access.service import requests
from core.authz.views import actor_for

register = template.Library()

COUNT_TTL = 60


@register.simple_tag(takes_context=True)
def access_header(context) -> Optional[Dict]:
    request = context.get("request")
    user = getattr(request, "user", None)
    if request is None or not getattr(settings, "AUTHZ_CONTEXT", False):
        return None
    if user is None or not user.is_authenticated:
        return None
    actor, _ = actor_for(request)
    if not requests.area_on(actor, None):
        return None
    approver = requests.manages_people(actor)
    return {
        "my_url": reverse("access-my"),
        "inbox_url": reverse("access-inbox") if approver else None,
        "count": _count(actor) if approver else 0,
    }


def _count(actor) -> int:
    """The approver's open-request count, cached per user for ``COUNT_TTL``
    seconds: the header renders on every page, and deciding each request
    costs queries (a system admin's escalation check most)."""
    key = f"access-inbox-count:{actor.user_id}"
    count = cache.get(key)
    if count is None:
        count = requests.inbox_count(actor)
        cache.set(key, count, COUNT_TTL)
    return count
