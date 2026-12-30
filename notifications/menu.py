"""Menu entry for the notification center (navigation/omnisearch catalogue)."""

from django.utils.translation import gettext

from core.base_menu import BaseMenu, MenuItem


class NotificationsMenu(BaseMenu):
    def get_name(self):
        return gettext("notifications.menu.section")

    def get_menu_items(self, request):
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return []
        return [
            MenuItem.create(
                name=gettext("notifications.menu.inbox"),
                url="notifications-list",
                key="notifications.menu.inbox",
            ),
            MenuItem.create(
                name=gettext("notifications.menu.settings"),
                url="notifications-settings",
                key="notifications.menu.settings",
            ),
        ]
