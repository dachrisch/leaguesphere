"""Orga menu entry for league managers creating a new team."""

from django.utils.translation import gettext as _

from core.authz.menu import menu_can
from core.base_menu import BaseMenu, MenuItem
from gamedays.menu import GamedaysMenuAdmin


class TeammanagerMenuOrgaEntry(BaseMenu):
    def get_name(self):
        return GamedaysMenuAdmin.get_name()

    def get_menu_items(self, request):
        if not menu_can(request, "team.manage", legacy=lambda: request.user.is_staff):
            return []
        return [
            MenuItem.create(
                name=_("teammanager.menu.create_team"),
                url="team-create",
                key="teammanager.menu.create_team",
            ),
            MenuItem.create(
                name=_("teammanager.menu.open_team_transfers"),
                url="team-leave-rename-list",
                key="teammanager.menu.open_team_transfers",
            ),
        ]
