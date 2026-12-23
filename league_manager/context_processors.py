from django.conf import settings
from django.utils.functional import SimpleLazyObject

from league_manager.navigation import build_nav_catalogue
from league_manager.utils.utils import get_menu_items
import league_manager


def global_menu(request):
    return {"menu_items": get_menu_items(request)}


def nav_catalogue(request):
    """Expose the navigation catalogue lazily: a template that never renders
    the header must not build the menus."""
    return {"nav_catalogue": SimpleLazyObject(lambda: build_nav_catalogue(request))}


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
    return {"chat_enabled": getattr(settings, "CHAT_AGENT_ENABLED", False)}


def chat_ticket_enabled(request):
    """The report/ticket UI needs both the copilot switch and a GitHub token."""
    return {
        "chat_ticket_enabled": bool(
            getattr(settings, "CHAT_AGENT_ENABLED", False)
            and getattr(settings, "GITHUB_TOKEN", "")
        )
    }
