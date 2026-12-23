from gamedays.constants import LEAGUE_GAMEDAY_CREATE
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
                name='<span class="badge bg-warning text-dark me-1" style="font-size: 0.65em; vertical-align: middle;">BETA</span> Spielberichtsbogen Lite',
                url=MATCHREPORT_GAMEDAY_LIST,  # Reverses to /gamedays/gameday/design/
                key="matchreport.menu.spielberichtsbogen_lite",
            ),
        ]
