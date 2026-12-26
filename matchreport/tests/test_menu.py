"""The Orga menu entry for the match report sheet."""

from types import SimpleNamespace

from django.test import RequestFactory, SimpleTestCase
from django.utils import translation

from matchreport.menu import MatchreportMenuAdmin


class MatchreportMenuTest(SimpleTestCase):
    def _items(self, language):
        request = RequestFactory().get("/")
        request.user = SimpleNamespace(is_staff=True, is_authenticated=True)
        with translation.override(language):
            return MatchreportMenuAdmin().get_menu_items(request)

    def test_menu_label_is_translated_and_has_no_beta_badge(self):
        assert self._items("de")[0]["name"] == "Spielberichtsbogen"
        assert self._items("en")[0]["name"] == "Match report"
        assert self._items("de")[0]["key"] == "matchreport.menu.spielberichtsbogen"
