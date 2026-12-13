from core.authz.menu import menu_can
from core.base_menu import BaseMenu, MenuItem


class JourneyMenu(BaseMenu):
    """Menu for journey dashboard with staff restriction (``analytics.read``)."""

    def get_name(self):
        """Return the menu group name."""
        return "Analytics"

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
                name="Journey Dashboard", url="journey-dashboard", permissions=[]
            )
        ]
