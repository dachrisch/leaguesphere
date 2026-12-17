"""The header's menu group names are shown in German (UI review #3146).

``get_menu_items`` translates a plain code label (the journey menu's
"Analytics") but leaves an already-translated lazy proxy alone.
"""

from unittest import mock

from django.test import SimpleTestCase
from django.utils.translation import gettext_lazy


class DisplayMenuNameTest(SimpleTestCase):
    # query-assertion-exempt: a pure helper, no database
    def test_a_plain_label_goes_through_gettext(self):
        from league_manager.utils.utils import display_menu_name

        with mock.patch(
            "league_manager.utils.utils.gettext", side_effect=lambda s: f"t:{s}"
        ):
            assert display_menu_name("Analytics") == "t:Analytics"

    # query-assertion-exempt: a pure helper, no database
    def test_a_lazy_proxy_is_left_alone(self):
        from league_manager.utils.utils import display_menu_name

        proxy = gettext_lazy("gamedays.menu.title")
        with mock.patch("league_manager.utils.utils.gettext") as translate:
            assert display_menu_name(proxy) is proxy
        translate.assert_not_called()
