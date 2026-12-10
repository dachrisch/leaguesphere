"""``{% can %}``: the template adapter of the authorization kernel (R1-5).

``{% load access %}`` then ``{% can "gameday.edit" gameday as may_edit %}``.
The decision is made once per action and object in a request (a page that
tests the same gameday three times asks once). Pass the template's current
condition as ``legacy=...`` to route it through the rollout switch: *off* and
*shadow* answer with it, *on* with the kernel. ``league=`` overrides the
request's active league. A variable the template lacks resolves to ``""``:
as an object it becomes ``None`` (no object), as ``legacy`` it is false (both
fail closed).
"""

from django import template

from core.authz import active_league, current_actor
from core.authz.adapters import check
from core.authz.views import actor_for

register = template.Library()

_UNSET = object()


@register.simple_tag(takes_context=True)
def can(context, action, obj=None, league=_UNSET, legacy=_UNSET):
    request = context.get("request")
    if request is None:
        actor, active = current_actor(), active_league()
    else:
        actor, active = actor_for(request)
    return check(
        actor,
        action,
        None if obj == "" else obj,
        active if league is _UNSET else league,
        None if legacy is _UNSET else (lambda: bool(legacy)),
    )
