"""German and English rendering of the gamedays templates."""

from types import SimpleNamespace

from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase
from django.utils import translation


class LeagueStatisticsTemplateTest(SimpleTestCase):
    """The statistics page renders German by default and English from the catalog."""

    def render(self, language):
        info = SimpleNamespace(
            player_scoring_table=None,
            player_touchdown_table=None,
            player_one_extra_point_table=None,
            player_two_extra_point_table=None,
            player_interception_table=None,
            player_safety_table=None,
            team_statistics_table=None,
            extended_info=False,
        )
        with translation.override(language):
            return render_to_string(
                "gamedays/statistics/league_statistics.html",
                {
                    "league": "Testliga",
                    "season": "2026",
                    "info": info,
                    "season_year_league_pattern": (
                        "league-gameday-list-and-year-and-league"
                    ),
                },
                request=RequestFactory().get("/"),
            )

    def test_every_empty_state_renders_in_both_languages(self):
        german = self.render("de")
        english = self.render("en")

        # four player tabs and the team statistics card
        assert (
            german.count("Statistiken sind nach den ersten Spielen der Liga verfügbar.")
            == 5
        )
        assert (
            english.count(
                "Statistics are available after the first games of the league."
            )
            == 5
        )
        assert (
            "Statistiken sind nach den ersten Spielen der Liga verfügbar."
            not in english
        )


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
