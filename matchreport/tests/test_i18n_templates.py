"""German and English rendering of the matchreport templates."""

from datetime import date, time
from types import SimpleNamespace

from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase
from django.utils import translation


class MatchreportTemplateTest(SimpleTestCase):
    """Screen and print templates render German by default, English from the catalog."""

    def test_gameday_list_renders_in_both_languages(self):
        with translation.override("de"):
            german = render_to_string(
                "matchreport/gameday_list.html",
                {"gameday_rows": []},
                request=RequestFactory().get("/"),
            )
        with translation.override("en"):
            english = render_to_string(
                "matchreport/gameday_list.html",
                {"gameday_rows": []},
                request=RequestFactory().get("/"),
            )

        assert "Spielberichtsbogen Lite" in german
        assert "Game sheet lite" in english
        assert (
            "Keine Spieltage für diese Auswahl gefunden. Bitte wähle ein Jahr und eine Liga."
            in german
        )
        assert (
            "No gamedays found for this selection. Please choose a year and a league."
            in english
        )

    def test_print_gameday_sheet_keeps_its_non_breaking_space_header(self):
        report = SimpleNamespace(
            gameday=SimpleNamespace(
                name="Testtag",
                date=date(2026, 5, 1),
                address="Testort",
                start=time(9, 0),
                league=SimpleNamespace(name="Testliga"),
            ),
            games=[],
            teams=[],
            passchecks=[],
            officials=[],
            penalty_totals=[],
            compliance=SimpleNamespace(
                is_checked=True, violation_count=0, reason_not_checked=""
            ),
        )
        context = {"report": report, "permissions": {"passchecks": False}}

        with translation.override("de"):
            german = render_to_string("matchreport/print/_gameday_sheet.html", context)
        with translation.override("en"):
            english = render_to_string("matchreport/print/_gameday_sheet.html", context)

        # a literal U+00A0 keeps "s." and "4" on one line, like master's &nbsp;
        assert '<th class="mark">s.\u00a04</th>' in german
        assert '<th class="mark">see 4</th>' in english
        assert "1 · Spiele und Ergebnisse" in german
        assert "1 · Games and results" in english
