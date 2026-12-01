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


def resolve_context(request):
    """Return a small, bounded, server-derived context snapshot."""
    key, label = ROUTE_CONTEXT.get(request.path, ("general", "Allgemein"))
    return {
        "route_key": key,
        "page_title": label[:120],
        "language": str(get_language())[:16],
        "authenticated": bool(request.user.is_authenticated),
    }
