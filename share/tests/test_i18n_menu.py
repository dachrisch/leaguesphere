"""English rendering of the share menu label (backend i18n extraction)."""

from django.utils import translation

from share.menu import ShareMenu


def test_share_menu_label_is_translated():
    menu = ShareMenu()

    with translation.override("de"):
        assert menu.get_menu_items(request=None)[0]["name"] == "📺 Widget einbetten"
    with translation.override("en"):
        assert menu.get_menu_items(request=None)[0]["name"] == "📺 Embed widget"
