"""Display helpers for the league audit page (R4-5; UI review #3146).

The audit keeps its raw values (a route pattern, a scope key); these filters
only format them for reading. Nothing here changes what is stored.
"""

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()


@register.filter
def wrap_route(route: str):
    """Escape ``route`` and allow a line break after each ``/``.

    A refused request records its URL pattern (``api/gamedays/<int:pk>/edit/``);
    letting it wrap at the slashes keeps the row short without breaking inside
    a word, and the escaping keeps the pattern text inert.
    """
    return mark_safe("/<wbr>".join(escape(part) for part in (route or "").split("/")))
