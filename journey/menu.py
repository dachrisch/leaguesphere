from django.utils.translation import gettext as _

from core.authz.menu import menu_can
from core.base_menu import BaseMenu, MenuItem


class JourneyMenu(BaseMenu):
    """Menu for journey dashboard with staff restriction (``analytics.read``)."""

    def get_name(self):
        """Return the menu group name."""
        return _("journey.menu.title")

    def get_menu_items(self, request):
        """The usage dashboard is ``analytics.read`` (staff while it is off)."""
        if not menu_can(
            request,
            "analytics.read",
            legacy=lambda: bool(getattr(request.user, "is_staff", False)),
        ):
            return []

        return [
            MenuItem.create(
                name=_("journey.menu.dashboard"),
                url="journey-dashboard",
                permissions=[],
                key="journey.menu.dashboard",
            )
        ]
