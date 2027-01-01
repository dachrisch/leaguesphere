from django.utils.translation import gettext as _

from gamedays.constants import (
    FLAGFUN_INDEX,
    LEAGUE_GAMEDAY_CREATE_CHOOSER,
    LEAGUE_GAMEDAY_LIST,
)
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
        return _("gamedays.menu.title")

    def get_menu_items(self, request):
        items = [
            MenuItem.create(
                name=_("gamedays.menu.overview"),
                url=LEAGUE_GAMEDAY_LIST,
                key="gamedays.menu.overview",
            )
        ]
        # A public read cannot express a switch (``gameday.read``'s area is
        # None), so R6-3 keeps this presentation rule as today's: non-staff see
        # the read-only designer link, staff use their Orga menu.
        if request.user.is_authenticated and not request.user.is_staff:
            items.append(
                MenuItem.create(
                    name=_("gamedays.menu.view_gameday"),
                    url="gameday_designer_app:index",
                    key="gamedays.menu.view_gameday",
                )
            )
        return items


class GamedaysMenuTeam(BaseMenu):
    """The public 'Spielorte' entry in the shared 'Team' dropdown."""

    @classmethod
    def get_name(cls):
        return "Team"

    def get_menu_items(self, request):
        items = [
            MenuItem.create(
                name=_("gamedays.menu.team_map"),
                url="venue-map-page",
                key="gamedays.menu.team_map",
            )
        ]
        user = getattr(request, "user", None)
        if getattr(user, "is_authenticated", False):
            items.append(
                MenuItem.create(
                    name=_("gamedays.menu.flagfun"),
                    url=FLAGFUN_INDEX,
                    key="gamedays.menu.flagfun",
                )
            )
        return items


class GamedaysMenuAdmin(BaseMenu):
    @classmethod
    def get_name(cls):
        return _("gamedays.menu.admin_title")

    def get_menu_items(self, request):
        items = []
        # R6-3: create a gameday is ``gameday.create`` (staff while off); the
        # Django admin is ``platform.configure`` (a SYSTEM_ADMIN's action).
        if menu_can(request, "gameday.create", legacy=lambda: request.user.is_staff):
            items.append(
                MenuItem.create(
                    name=_("gamedays.menu.create_gameday"),
                    url=LEAGUE_GAMEDAY_CREATE_CHOOSER,
                    key="gamedays.menu.create_gameday",
                )
            )
        if menu_can(
            request, "platform.configure", legacy=lambda: request.user.is_staff
        ):
            items.append(
                MenuItem.create(
                    name=_("gamedays.menu.backend"),
                    url="admin:index",
                    key="gamedays.menu.backend",
                )
            )
        return items
