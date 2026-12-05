from django.conf import settings

from league_manager.utils.utils import get_menu_items
import league_manager


def global_menu(request):
    return {"menu_items": get_menu_items(request)}


def version_number(request):
    return {"APP_VERSION_NUMBER": league_manager.__version__}


def pages_links(request):
    return {
        "PAGES_LINKS": getattr(settings, "PAGES_LINKS", {}),
    }


def debug_status(request):
    return {"DEBUG": settings.DEBUG}


def demo_mode(request):
    return {"DEMO_MODE": getattr(settings, "DEMO_MODE", False)}


def chat_enabled(request):
    """Expose the server-side copilot switch so the global launcher is not
    rendered while the API would answer 503."""
    enabled = getattr(settings, "CHAT_AGENT_ENABLED", False)
    return {
        "chat_enabled": enabled,
        # "Problem melden" needs the issues token; without it the widget hides
        # the button instead of offering a flow that answers 503.
        "chat_tickets_enabled": enabled
        and bool(getattr(settings, "CHAT_GITHUB_ISSUES_TOKEN", "")),
    }
