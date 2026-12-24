"""German and English rendering of the dbaccess templates.

The dbaccess UI text is English today, so the German catalog carries it
verbatim (ADR 0033) and both renders show the same wording; the assertions
prove the catalogs are filled instead of falling back to the keys.
"""

from types import SimpleNamespace

from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase
from django.utils import translation


class DbaccessTemplateCatalogTest(SimpleTestCase):
    def test_state_badges_render_from_the_catalog_in_both_languages(self):
        for language, badge in (
            ("de", "wartet auf Freigabe"),
            ("en", "awaiting approval"),
        ):
            with translation.override(language):
                html = render_to_string(
                    "dbaccess/_state_badge.html", {"state": "requested"}
                )

            assert badge in html
            assert "dbaccess.state.requested" not in html

    def test_forbidden_page_renders_in_both_languages(self):
        context = {
            "title": "Refused",
            "detail": "No access.",
            "access_request": SimpleNamespace(pk=1),
        }
        for language, back, title in (
            ("de", "Zurück zur Anfrage", "Temporärer Datenbankzugang"),
            ("en", "Back to the request", "Temporary database access"),
        ):
            with translation.override(language):
                html = render_to_string(
                    "dbaccess/forbidden.html",
                    context,
                    request=RequestFactory().get("/"),
                )

            assert back in html
            assert title in html
            assert "dbaccess.forbidden.back_to_request" not in html

    def test_the_overflow_chip_renders_one_plus_in_both_languages(self):
        context = {"tables": ["a", "b", "c", "d"], "limit": 1}

        for language, chip in (("de", "+3 weitere"), ("en", "+3 more")):
            with translation.override(language):
                html = render_to_string("dbaccess/_tables.html", context)

            assert chip in html
            assert f"+{chip}" not in html
