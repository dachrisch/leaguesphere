"""German and English rendering of the liveticker templates."""

from django.template.loader import render_to_string
from django.test import SimpleTestCase
from django.utils import translation


class SwissStandingsTemplateTest(SimpleTestCase):
    """The public Swiss standings page renders German by default and English from the catalog."""

    def render(self, language):
        with translation.override(language):
            return render_to_string(
                "liveticker/swiss_standings.html",
                {
                    "standings": [],
                    "gameday": None,
                    "rounds_completed": 0,
                    "rounds_total": 0,
                },
            )

    def test_empty_standings_render_in_both_languages(self):
        german = self.render("de")
        english = self.render("en")

        assert 'lang="de"' in german
        assert 'lang="en"' in english
        assert (
            "Für diesen Spieltag existiert (noch) keine Tabelle im Schweizer System."
            in german
        )
        assert "No Swiss standings exist (yet) for this gameday." in english
        assert (
            "Für diesen Spieltag existiert (noch) keine Tabelle im Schweizer System."
            not in english
        )
