from core.authz.menu import menu_can
from core.base_menu import BaseMenu, MenuDivider, MenuItem
from django.conf import settings
from django.utils.translation import gettext as _
from gamedays.menu import GamedaysMenuAdmin
from liveticker.constants import LIVETICKER_V2_HOME
from passcheck.urls import PASSCHECK_APP

# Roster management moved to ``roster`` in Phase R2. The names are plain
# strings on purpose: passcheck must not import roster (they are siblings), and
# MenuItem.create() reverses a name anyway.
ROSTER_TRANSFER_LIST = "roster-transfer-list"
ROSTER_PLAYER_CREATE = "roster-player-create"
ROSTER_PASS_NUMBER_LIST = "roster-pass-number-list"
# The public club index (#3471); it stays open when the roster pages are gated.
CLUB_LIST = "club-list"


class PasscheckMenu(BaseMenu):
    def get_name(self):
        return _("passcheck.menu.title")

    def get_menu_items(self, request):
        default_menu = [
            MenuItem.create(
                name=_("passcheck.menu.overview"),
                url=CLUB_LIST,
                key="passcheck.menu.overview",
            ),
            MenuItem.create(
                name=_("passcheck.menu.open_transfers"),
                url=ROSTER_TRANSFER_LIST,
                key="passcheck.menu.open_transfers",
            ),
        ]
        if request.user.is_authenticated and menu_can(
            request, "roster.edit", legacy=lambda: True
        ):
            default_menu.append(
                MenuItem.create(
                    name=_("passcheck.menu.create_player"),
                    url=ROSTER_PLAYER_CREATE,
                    key="passcheck.menu.create_player",
                )
            )
        default_menu.extend(
            [
                MenuDivider.create(),
                MenuItem.create(
                    name=_("passcheck.menu.scorecard_passcheck"),
                    url=PASSCHECK_APP,
                    key="passcheck.menu.scorecard_passcheck",
                ),
                # The v2 app is the field capture client. It lives here rather
                # than in its own menu.py because menus append in INSTALLED_APPS
                # order and scorecard_v2 sits above passcheck, which would put it
                # at the top of the menu. Served to anonymous users too; the app
                # redirects to the login page itself.
                MenuItem.create(
                    name=_("passcheck.menu.scorecard_v2"),
                    url="scorecard-v2-home",
                    key="passcheck.menu.scorecard_v2",
                ),
                # The ticker is the crew's other field tool, so it sits next to
                # the scorecard. Public like the ticker itself; the header's
                # LIVE/heute link stays the primary entry.
                MenuItem.create(
                    name=_("passcheck.menu.liveticker_v2"),
                    url=LIVETICKER_V2_HOME,
                    key="passcheck.menu.liveticker_v2",
                ),
            ]
        )
        return default_menu


class PasscheckMenuAddEntryToOrgaGameday(BaseMenu):
    """The two roster inboxes: visible to every signed-in account.

    With the RBAC context on, both entries stay in the menu for every
    signed-in user; the inbox pages mask the rows per team/league instead of
    hiding the entry. While the flag is off the legacy staff rule remains.
    """

    def get_name(self):
        return GamedaysMenuAdmin.get_name()

    def _entries(self, include_pass_number: bool) -> list:
        items = [
            MenuItem.create(
                name=_("passcheck.menu.open_transfers"),
                url=ROSTER_TRANSFER_LIST,
                key="passcheck.menu.open_transfers",
            ),
        ]
        if include_pass_number:
            items.append(
                MenuItem.create(
                    name=_("passcheck.menu.pass_number_requests"),
                    url=ROSTER_PASS_NUMBER_LIST,
                    key="passcheck.menu.pass_number_requests",
                )
            )
        return items

    def get_menu_items(self, request):
        user = getattr(request, "user", None)
        if not getattr(settings, "AUTHZ_CONTEXT", False):
            if not menu_can(
                request,
                "transfer.approve",
                legacy=lambda: getattr(user, "is_staff", False),
            ):
                return []
            return self._entries(
                menu_can(
                    request,
                    "league.configure",
                    legacy=lambda: getattr(user, "is_staff", False),
                )
            )
        if user is None or not getattr(user, "is_authenticated", False):
            return []
        return self._entries(include_pass_number=True)
