from django.conf import settings

from core.base_menu import BaseMenu, MenuItem, MenuDivider
from core.authz.menu import menu_can
from django.utils.translation import gettext as _
from officials.urls import (
    OFFICIALS_LIST_FOR_ALL_TEAMS,
    OFFICIALS_STATISTICS,
    OFFICIALS_GAME_OFFICIALS_APPEARANCE,
    OFFICIALS_GAMEOFFICIAL_IMPORT_UPLOAD,
    OFFICIALS_LICENSE_CHECK,
    OFFICIALS_COURSE_SIGNUP_SYNC,
    OFFICIALS_MY_ASSIGNMENTS_NAV,
)


class OfficialsMenu(BaseMenu):
    def get_name(self):
        return _("officials.menu.title")

    def get_menu_items(self, request):
        items = [
            MenuItem.create(
                name=_("officials.menu.overview"),
                url=OFFICIALS_LIST_FOR_ALL_TEAMS,
                key="officials.menu.overview",
            ),
            MenuItem.create(
                name=_("officials.menu.statistics"),
                url=OFFICIALS_STATISTICS,
                key="officials.menu.statistics",
            ),
            MenuItem.create(
                name=_("officials.menu.all_assignments"),
                url=OFFICIALS_GAME_OFFICIALS_APPEARANCE,
                key="officials.menu.all_assignments",
            ),
        ]
        if menu_can(
            request, "officials.manage", legacy=lambda: request.user.is_superuser
        ):
            # Single entry point for all official entries - the upload
            # page itself offers the file upload plus both manual-entry
            # fallbacks (internal/external without file), so the two
            # separate manual menu items were redundant.
            items.append(
                MenuItem.create(
                    name=_("officials.menu.entries"),
                    url=OFFICIALS_GAMEOFFICIAL_IMPORT_UPLOAD,
                    key="officials.menu.entries",
                )
            )
            if settings.MOODLE_URL:
                items.append(
                    MenuItem.create(
                        name=_("officials.menu.moodle_report"),
                        url="/officials/moodle-report/?ids=",
                        is_static=True,
                        key="officials.menu.moodle_report",
                    )
                )
                items.append(
                    MenuItem.create(
                        name="Moodle Kurse synchronisieren",
                        url=OFFICIALS_COURSE_SIGNUP_SYNC,
                        key="officials.menu.moodle_sync",
                    )
                )
                items.append(
                    MenuItem.create(
                        name=_("officials.menu.moodle_license_check"),
                        url=OFFICIALS_LICENSE_CHECK,
                        url_kwargs={"course_id": "15"},
                        key="officials.menu.moodle_license_check",
                    )
                )
        items.extend(
            [
                MenuDivider.create(),
                MenuItem.create(
                    name=_("officials.menu.my_assignments"),
                    url=OFFICIALS_MY_ASSIGNMENTS_NAV,
                    key="officials.menu.my_assignments",
                ),
            ]
        )

        return items
