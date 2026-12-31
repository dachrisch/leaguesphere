"""Display helpers for the access pages and the shared 403 (UI review #3146).

Only formatting and labels: the refusal payload and the stored values stay
what they are.
"""

from django import template
from django.utils.translation import gettext as _

from access import actions as catalogue
from gamedays.models import Club, League, Team

register = template.Library()


@register.filter
def scope_name(held, names):
    """The league/team name of a ``Held`` grant, from the view's ``scope_names``."""
    if held.club_id:
        key = f"club:{held.club_id}"
    elif held.team_id:
        key = f"team:{held.team_id}"
    elif held.league_id:
        key = f"league:{held.league_id}"
    else:
        return _("access.display.platform")
    return (names or {}).get(key, key)


@register.simple_tag
def refusal_sentence(refusal):
    """A German sentence naming the refused right and scope, or ``""``.

    ``refusal`` is the 403's ``{action, scope}`` payload (R4-7). One query for
    the scope's name; none without a refusal.
    """
    if not refusal:
        return ""
    action = catalogue.ACTIONS.get(refusal.get("action", ""))
    right = action.label_de if action else _("access.display.this_action")
    kind, _unused, pk = (refusal.get("scope") or "").partition(":")
    place = ""
    if pk.isdigit():
        model = (
            League
            if kind == "league"
            else Club if kind == "club" else Team if kind == "team" else None
        )
        if model is not None:
            place = model.objects.filter(pk=pk).values_list("name", flat=True).first()
    if place:
        return _("access.display.refusal_scoped") % {"right": right, "place": place}
    return _("access.display.refusal") % {"right": right}
