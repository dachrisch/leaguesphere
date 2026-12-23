"""German and English rendering of the gamedays templates."""

from types import SimpleNamespace

from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase
from django.utils import translation


class LeagueStatisticsTemplateTest(SimpleTestCase):
    """The statistics page renders German by default and English from the catalog."""

    def render(self, language, show_names=False):
        tab = SimpleNamespace(key="points", title="", columns=[], rows=[])
        with translation.override(language):
            return render_to_string(
                "gamedays/statistics/league_statistics.html",
                {
                    "league_name": "Testliga",
                    "selected_year": 2026,
                    "years": [2026],
                    "player_tabs": [tab],
                    "teams": [],
                    "show_names": show_names,
                    "season_url_name": "league-gameday-statistics",
                    "league_url_name": "league-gameday-list-and-year-and-league",
                },
                request=RequestFactory().get("/"),
            )

    def test_every_empty_state_renders_in_both_languages(self):
        german = self.render("de")
        english = self.render("en")

        # one player tab and the team table
        assert (
            german.count("Statistiken sind nach den ersten Spielen der Liga verfügbar.")
            == 2
        )
        assert (
            english.count(
                "Statistics are available after the first games of the league."
            )
            == 2
        )
        assert (
            "Statistiken sind nach den ersten Spielen der Liga verfügbar."
            not in english
        )
        assert "Spieler erscheinen mit Trikotnummer" in german
        assert "Players appear by jersey number" in english

    def test_named_players_note_renders_in_both_languages(self):
        german = self.render("de", show_names=True)
        english = self.render("en", show_names=True)

        assert (
            "Spielernamen stammen aus den Passchecks der einzelnen Spieltage; "
            "ohne Eintrag erscheint die Trikotnummer." in german
        )
        assert (
            "Player names come from the passchecks of the individual gamedays; "
            "without an entry the jersey number is shown." in english
        )
        assert "Spieler erscheinen mit Trikotnummer" not in german


class LeagueSetupTemplateTest(SimpleTestCase):
    """The season setup page keeps its markup around translated sentences."""

    def render(self, language):
        season = SimpleNamespace(name="2026", pk=1)
        previous = SimpleNamespace(name="2025", pk=2)
        with translation.override(language):
            return render_to_string(
                "gamedays/season/league_setup.html",
                {
                    "season": season,
                    "previous_season": previous,
                    "source_seasons": [previous],
                    "rows": [],
                    "all_teams": [],
                    "designer_url": "/designer/",
                    "gameday_create_url": "/gamedays/new/",
                },
                request=RequestFactory().get("/"),
            )

    def test_previous_season_copy_keeps_its_bold_name(self):
        german = self.render("de")
        english = self.render("en")

        assert "Übernimmt die Ligen und Teams aus <strong>2025</strong>." in german
        assert "Copies the leagues and teams from <strong>2025</strong>." in english
