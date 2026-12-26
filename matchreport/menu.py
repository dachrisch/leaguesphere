from django.utils.translation import gettext as _
from gamedays.menu import GamedaysMenuAdmin
from core.authz.menu import menu_can
from core.base_menu import BaseMenu, MenuItem

from .constants import MATCHREPORT_GAMEDAY_LIST


class MatchreportMenuAdmin(BaseMenu):
    @classmethod
    def get_name(cls):
        return GamedaysMenuAdmin.get_name()

    def get_menu_items(self, request):
        if not menu_can(
            request, "matchreport.read", legacy=lambda: request.user.is_staff
        ):
            return []
        return [
            MenuItem.create(
                name=_("matchreport.menu.spielberichtsbogen"),
                url=MATCHREPORT_GAMEDAY_LIST,  # Reverses to /gamedays/gameday/design/
                key="matchreport.menu.spielberichtsbogen",
            ),
        ]
