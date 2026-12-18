"""The matchreport backend renders German by default and English from its catalog.

The de catalog carries the wording the UI shows today, so the German
assertions below are the visible text; the English ones prove the en catalog
is filled for the same keys.
"""

from django.test import SimpleTestCase
from django.utils import translation

from matchreport.service.matchreport_service import translated_passcheck_headers


class MatchreportBackendI18nTest(SimpleTestCase):
    def test_passcheck_csv_headers_render_in_both_languages(self):
        with translation.override("de"):
            assert translated_passcheck_headers() == [
                "Trikotnr.",
                "Spieler Team",
                "Passnummer",
                "Vorname",
                "Nachname",
                "Geburtsdatum",
                "Geschlecht",
            ]

        with translation.override("en"):
            assert translated_passcheck_headers() == [
                "Jersey no.",
                "Player team",
                "Pass number",
                "First name",
                "Last name",
                "Date of birth",
                "Sex",
            ]
