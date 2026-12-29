"""The home backend renders German by default and English from its catalog.

The German assertions are the wording the page shows today; the English ones
prove the en catalog is filled for the same keys.
"""

from datetime import date, datetime, timedelta

from django.test import SimpleTestCase
from django.utils import translation

from home.service.cards import builders
from home.service.home_service import _greeting

TODAY = date(2026, 12, 16)


class HomeCatalogRenderTest(SimpleTestCase):
    def test_severity_text_renders_in_both_languages(self):
        with translation.override("de"):
            assert builders._severity_text(builders.SEVERITY_WARNING) == "Achtung"
        with translation.override("en"):
            assert builders._severity_text(builders.SEVERITY_WARNING) == "Attention"

    def test_countdown_and_ago_plurals_render_in_both_languages(self):
        with translation.override("de"):
            assert builders._countdown(TODAY, TODAY) == "heute"
            assert builders._countdown(TODAY + timedelta(days=1), TODAY) == "in 1 Tag"
            assert builders._countdown(TODAY + timedelta(days=3), TODAY) == "in 3 Tagen"
            assert builders._ago(1) == "vor 1 Tag"
            assert builders._ago(9) == "vor 1 Woche"
        with translation.override("en"):
            assert builders._countdown(TODAY, TODAY) == "today"
            assert builders._countdown(TODAY + timedelta(days=1), TODAY) == "in 1 day"
            assert builders._countdown(TODAY + timedelta(days=3), TODAY) == "in 3 days"
            assert builders._ago(1) == "1 day ago"
            assert builders._ago(9) == "1 week ago"

    def test_next_gameday_card_renders_in_both_languages(self):
        gameday = type(
            "Gameday", (), {"name": "Testspieltag", "date": TODAY + timedelta(days=2)}
        )()
        games = [{"scheduled": None, "field": 1, "opponent": "Gegner"}]

        with translation.override("de"):
            card = builders.next_gameday_card(gameday, games, TODAY)
            assert card["title"] == "Nächster Spieltag"
            assert card["rows"][0]["text"] == "Zeit offen · Feld 1 · Gegner"
        with translation.override("en"):
            card = builders.next_gameday_card(gameday, games, TODAY)
            assert card["title"] == "Next gameday"
            assert card["rows"][0]["text"] == "Time open · Field 1 · Gegner"

    def test_greeting_renders_in_both_languages(self):
        morning = datetime(2026, 12, 16, 9)
        with translation.override("de"):
            assert _greeting(morning) == "Guten Morgen"
        with translation.override("en"):
            assert _greeting(morning) == "Good morning"

    def test_club_provider_renders_in_both_languages(self):
        from home.service.cards import providers

        club = type("Club", (), {"name": "Adler", "slug": "adler"})()
        with translation.override("de"):
            context = providers._club_context(club)
            assert context["role_text"] == "Vereinsmanager für Adler"
            assert context["cards"][0]["title"] == "Vereinsverwaltung"
            assert context["cards"][0]["links"][0]["label"] == "Verein öffnen"
        with translation.override("en"):
            context = providers._club_context(club)
            assert context["role_text"] == "Club manager for Adler"
            assert context["cards"][0]["title"] == "Club administration"
            assert context["cards"][0]["links"][0]["label"] == "Open club"
