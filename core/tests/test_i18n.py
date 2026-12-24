"""The core backend renders German by default and English from its catalog.

The text the UI shows today is English, so the German catalog carries it
verbatim (ADR 0033); the assertions prove both catalogs have a filled entry
instead of falling back to the semantic key.
"""

from django.test import SimpleTestCase
from django.utils import translation

from core.authz.errors import REFUSED_DETAIL


class CoreCatalogRenderTest(SimpleTestCase):
    def test_refused_detail_renders_in_both_languages(self):
        for language, expected in (
            ("de", "Du hast keine Berechtigung für diese Aktion."),
            ("en", "You are not allowed to do this."),
        ):
            with translation.override(language):
                assert str(REFUSED_DETAIL) == expected

    def test_unknown_league_detail_renders_in_both_languages(self):
        from django.utils.translation import gettext

        for language, expected in (("de", "Unbekannte Liga"), ("en", "unknown league")):
            with translation.override(language):
                assert gettext("core.authz.unknown_league") == expected
