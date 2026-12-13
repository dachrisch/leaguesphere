from gamedays.constants import LEAGUE_GAMEDAY_CREATE_CHOOSER, LEAGUE_GAMEDAY_LIST
from core.authz.menu import menu_can
from core.base_menu import BaseMenu, MenuItem


class GamedaysMenu(BaseMenu):
    """The public 'Spieltage' dropdown.

    The gameday list is the one entry everybody gets; non-staff also get the
    read-only designer link here instead of in a separate 'Designer' menu.
    Staff reach the designer from their 'Orga' menu.
    """

    @classmethod
    def get_name(cls):
        return "Spieltage"

    def get_menu_items(self, request):
        items = [MenuItem.create(name="Übersicht", url=LEAGUE_GAMEDAY_LIST)]
        # A public read cannot express a switch (``gameday.read``'s area is
        # None), so R6-3 keeps this presentation rule as today's: non-staff see
        # the read-only designer link, staff use their Orga menu.
        if request.user.is_authenticated and not request.user.is_staff:
            items.append(
                MenuItem.create(
                    name="Spieltag ansehen",
                    url="gameday_designer_app:index",
                )
            )
        return items


class GamedaysMenuAdmin(BaseMenu):
    @classmethod
    def get_name(cls):
        return "Orga"

    def get_menu_items(self, request):
        items = []
        # R6-3: create a gameday is ``gameday.create`` (staff while off); the
        # Django admin is ``platform.configure`` (a SYSTEM_ADMIN's action).
        if menu_can(request, "gameday.create", legacy=lambda: request.user.is_staff):
            items.append(
                MenuItem.create(
                    name="Spieltag erstellen",
                    url=LEAGUE_GAMEDAY_CREATE_CHOOSER,
                )
            )
        if menu_can(
            request, "platform.configure", legacy=lambda: request.user.is_staff
        ):
            items.append(
                MenuItem.create(
                    name="Backend",
                    url="admin:index",
                )
            )
        return items
