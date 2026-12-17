"""German and English rendering of the league table template."""

from django.template.loader import render_to_string
from django.test import SimpleTestCase
from django.utils import translation


class LeagueTableTemplateTest(SimpleTestCase):
    """The standings table renders German by default and English from the catalog."""

    def render(self, language):
        with translation.override(language):
            return render_to_string(
                "leaguetable/league_table.html",
                {"info": {"table": []}, "show_team_ids": False},
            )

    def test_alpine_toggle_labels_render_in_both_languages(self):
        german = self.render("de")
        english = self.render("en")

        # the labels live inside the Alpine x-text expression of the attribute
        assert "Kurze Tabellennamen anzeigen" in german
        assert "Show short table names" in english
        assert "TieBreak Spalten ausblenden" in german
        assert "Hide tiebreak columns" in english

    def test_column_headers_render_in_both_languages(self):
        german = self.render("de")
        english = self.render("en")

        assert "Rang" in german and "Rank" in english
        assert "Erzielte Punkte" in german and "Points scored" in english
        assert "Summe Erzielte Punkte" in german and "Total points scored" in english
