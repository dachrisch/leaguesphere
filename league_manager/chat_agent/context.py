from urllib.parse import urlsplit

from django.utils.translation import get_language

# Server-owned route registry. Client-supplied URLs, roles and scope claims are
# never accepted as context.
ROUTE_CONTEXT = {
    "/help/": ("help", "Hilfe"),
    "/gamedays/": ("gamedays", "Spieltage"),
    "/home/": ("home", "Startseite"),
    "/passcheck/": ("passcheck", "Passcheck"),
    "/liveticker/": ("liveticker", "Liveticker"),
}
GENERAL = ("general", "Allgemein")


def _page_path(request):
    """The path of the page the widget runs on, from a same-origin Referer.

    The chat API is called from the page, so ``request.path`` is always the
    API route. The Referer only selects one of the fixed labels above; it is
    never used for scope or permissions, and another origin's page is ignored.
    """
    referer = urlsplit(request.META.get("HTTP_REFERER", ""))
    if referer.netloc != request.get_host():
        return ""
    return referer.path


def _route(path):
    """The registry entry whose prefix matches ``path``, or ``GENERAL``."""
    for prefix, route in ROUTE_CONTEXT.items():
        if path.startswith(prefix):
            return route
    return GENERAL


def resolve_context(request):
    """Return a small, bounded, server-derived context snapshot."""
    key, label = _route(_page_path(request))
    return {
        "route_key": key,
        "page_title": label[:120],
        "language": str(get_language())[:16],
        "authenticated": bool(request.user.is_authenticated),
    }
