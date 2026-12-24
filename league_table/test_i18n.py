"""German and English rendering of the league table template."""

from django.template.loader import render_to_string
from django.test import SimpleTestCase
from django.utils import translation

from league_table.forms import LeagueSeasonConfigForm
from league_table.models import (
    LeagueRulesetTieBreak,
    LeagueSeasonConfig,
    TieBreakStep,
)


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
        assert "Tiebreak\\u002DSpalten ausblenden" in german  # escapejs
        assert "Hide tiebreak columns" in english

    def test_column_headers_render_in_both_languages(self):
        german = self.render("de")
        english = self.render("en")

        assert "Rang" in german and "Rank" in english
        assert "Erzielte Punkte" in german and "Points scored" in english
        assert "Summe erzielte Punkte" in german and "Total points scored" in english


class LeagueTableBackendI18nTest(SimpleTestCase):
    """Model metadata, form labels and choices render German by default.

    The de catalog keeps the wording the UI shows today; the English
    assertions prove the en catalog is filled for the same keys.
    """

    def test_config_form_labels_render_in_both_languages(self):
        form = LeagueSeasonConfigForm()

        with translation.override("de"):
            assert str(form["is_current"].label) == "Aktuelle Saison dieser Liga"
        with translation.override("en"):
            assert str(form["is_current"].label) == "Current season of this league"

    def test_model_help_text_renders_in_both_languages(self):
        field = LeagueSeasonConfig._meta.get_field("min_officials_f4_per_game")

        with translation.override("de"):
            assert str(field.help_text) == (
                "Mindestanzahl an Offiziellen pro Spiel mit mindestens F4-Lizenz"
            )
        with translation.override("en"):
            assert str(field.help_text) == (
                "Minimum number of officials per game with at least an F4 license"
            )

    def test_tie_break_choice_labels_render_in_both_languages(self):
        choices = dict(TieBreakStep._meta.get_field("key").choices)

        with translation.override("de"):
            assert str(choices["win_quotient"]) == "Ligaquotient"
        with translation.override("en"):
            assert str(choices["win_quotient"]) == "League quotient"

    def test_sort_order_choice_labels_render_in_both_languages(self):
        choices = dict(LeagueRulesetTieBreak._meta.get_field("sort_order").choices)

        with translation.override("de"):
            assert str(choices["ascending"]) == "Aufsteigend"
        with translation.override("en"):
            assert str(choices["ascending"]) == "Ascending"
