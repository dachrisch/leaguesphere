from core.authz.menu import menu_can
from core.base_menu import BaseMenu, MenuDivider, MenuItem
from gamedays.menu import GamedaysMenuAdmin
from liveticker.constants import LIVETICKER_V2_HOME
from passcheck.urls import PASSCHECK_APP

# Roster management moved to ``roster`` in Phase R2. The names are plain
# strings on purpose: passcheck must not import roster (they are siblings), and
# MenuItem.create() reverses a name anyway.
ROSTER_LIST_FOR_ALL_TEAMS = "roster-list-for-all-teams"
ROSTER_TRANSFER_LIST = "roster-transfer-list"
ROSTER_PLAYER_CREATE = "roster-player-create"
ROSTER_PASS_NUMBER_LIST = "roster-pass-number-list"


class PasscheckMenu(BaseMenu):
    def get_name(self):
        return "Team"

    def get_menu_items(self, request):
        default_menu = [
            MenuItem.create(
                name="Übersicht",
                url=ROSTER_LIST_FOR_ALL_TEAMS,
            ),
            MenuItem.create(
                name="offene Transfers",
                url=ROSTER_TRANSFER_LIST,
            ),
        ]
        if request.user.is_authenticated and menu_can(
            request, "roster.edit", legacy=lambda: True
        ):
            default_menu.append(
                MenuItem.create(name="Player erstellen", url=ROSTER_PLAYER_CREATE)
            )
        default_menu.extend(
            [
                MenuDivider.create(),
                MenuItem.create(name="Scorecard / Passcheck", url=PASSCHECK_APP),
                # The v2 app is the field capture client. It lives here rather
                # than in its own menu.py because menus append in INSTALLED_APPS
                # order and scorecard_v2 sits above passcheck, which would put it
                # at the top of the menu. Served to anonymous users too; the app
                # redirects to the login page itself.
                MenuItem.create(
                    name="\U0001f4f1 Scorecard v2 (Beta)", url="scorecard-v2-home"
                ),
                # The ticker is the crew's other field tool, so it sits next to
                # the scorecard. Public like the ticker itself; the header's
                # LIVE/heute link stays the primary entry.
                MenuItem.create(
                    name="\U0001f4e1 Liveticker v2", url=LIVETICKER_V2_HOME
                ),
            ]
        )
        return default_menu


class PasscheckMenuAddEntryToOrgaGameday(BaseMenu):
    def get_name(self):
        return GamedaysMenuAdmin.get_name()

    def get_menu_items(self, request):
        if not menu_can(
            request, "transfer.approve", legacy=lambda: request.user.is_staff
        ):
            return []
        items = [
            MenuItem.create(
                name="offene Transfers",
                url=ROSTER_TRANSFER_LIST,
            ),
        ]
        if menu_can(request, "league.configure", legacy=lambda: request.user.is_staff):
            items.append(
                MenuItem.create(
                    name="Passnummern-Anträge",
                    url=ROSTER_PASS_NUMBER_LIST,
                )
            )
        return items
