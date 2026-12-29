"""Public gameday page shows Swiss standings (#3491)."""

import datetime
from types import SimpleNamespace
from unittest.mock import patch

from bs4 import BeautifulSoup
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from gameday_designer.service import gamedays_hooks
from gameday_designer.service.swiss_tournament_service import (
    SwissTournamentError,
    SwissTournamentService,
)
from gamedays.constants import LEAGUE_GAMEDAY_DETAIL
from gamedays.models import Gameinfo, Gameresult, Gameday, League, Season, Team
from gamedays.service.gameday_swiss import swiss_standings_context
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


class TestPublicGamedaySwissStandings(TestCase):
    def _swiss_gameday(self, teams_count=4):
        season = Season.objects.create(name="2026")
        league = League.objects.create(name="Swiss Public")
        author = User.objects.create(username="swiss-page-author")
        gameday = Gameday.objects.create(
            status=Gameday.STATUS_PUBLISHED,
            name="Swiss Public Gameday",
            season=season,
            league=league,
            date=datetime.date.today(),
            start=datetime.time(9, 0),
            format="swiss",
            author=author,
        )
        teams = [
            Team.objects.create(
                name=f"SwissT{i}",
                description=f"Swiss Team {i}",
                location="City",
            )
            for i in range(teams_count)
        ]
        service = SwissTournamentService(gameday)
        service.setup(
            seed_team_ids=[team.pk for team in teams],
            rounds=2,
            fields=2,
            game_duration=30,
        )
        return gameday, teams, service

    # query-assertion-exempt: public page integration regression; query shape is covered by the gameday page query-count tests
    def test_public_gameday_page_renders_swiss_standings_in_both_tables(self):
        gameday, teams, service = self._swiss_gameday()
        generated = service.generate_round()
        for game_id in generated["game_ids"]:
            game = Gameinfo.objects.get(pk=game_id)
            for result in Gameresult.objects.filter(gameinfo=game):
                result.fh = 10 if result.isHome else 0
                result.sh = 0
                result.save()
            game.status = Gameinfo.STATUS_COMPLETED
            game.save()

        pin_request_path_caches()
        response = self.client.get(
            reverse(LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk}),
            HTTP_ACCEPT_LANGUAGE="de",
        )

        self.assertEqual(response.status_code, 200)
        soup = BeautifulSoup(response.content.decode(), "html.parser")
        for section_id in ("vorrunden-tabelle", "abschlusstabelle"):
            section = soup.find(id=section_id)
            self.assertIsNotNone(
                section.find(attrs={"data-testid": "gameday-swiss-standings"})
            )
            self.assertIn("Runde 1/2", section.get_text(" "))
            self.assertIn("Swiss Team 0", section.get_text(" "))
        self.assertNotIn(
            "Die Tabelle erscheint, sobald Vorrundenspiele im Spielplan stehen.",
            soup.find(id="vorrunden-tabelle").get_text(" "),
        )
        self.assertNotIn(
            "Abschlusstabelle wird berechnet, sobald alle Spiele beendet sind.",
            soup.find(id="abschlusstabelle").get_text(" "),
        )

    # query-assertion-exempt: public page integration regression; query shape is covered by the gameday page query-count tests
    def test_setup_without_generated_games_still_shows_swiss_standings(self):
        gameday, teams, _service = self._swiss_gameday()

        pin_request_path_caches()
        response = self.client.get(
            reverse(LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk}),
            HTTP_ACCEPT_LANGUAGE="de",
        )

        self.assertEqual(response.status_code, 200)
        soup = BeautifulSoup(response.content.decode(), "html.parser")
        section = soup.find(id="vorrunden-tabelle")
        self.assertIsNotNone(
            section.find(attrs={"data-testid": "gameday-swiss-standings"})
        )
        self.assertIn("Swiss Team 0", section.get_text(" "))

    # query-assertion-exempt: public page check for non-Swiss gameday; query shape covered by gameday page tests
    def test_non_swiss_gameday_keeps_the_regular_tables(self):
        from gamedays.tests.setup_factories.db_setup import DBSetup

        gameday = DBSetup().create_empty_gameday()

        pin_request_path_caches()
        response = self.client.get(
            reverse(LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk}),
            HTTP_ACCEPT_LANGUAGE="de",
        )

        self.assertEqual(response.status_code, 200)
        soup = BeautifulSoup(response.content.decode(), "html.parser")
        self.assertIsNone(soup.find(attrs={"data-testid": "gameday-swiss-standings"}))


class TestSwissStandingsContext(TestCase):
    # query-assertion-exempt: shim/context branch test; no page query budget
    def test_returns_context_only_with_a_swiss_setup(self):
        no_games = SimpleNamespace(has_swiss_games=lambda: False)
        games = SimpleNamespace(has_swiss_games=lambda: True)
        self.assertIsNone(
            swiss_standings_context(
                SimpleNamespace(designer_state=None, format="6_2"), no_games
            )
        )
        self.assertIsNone(
            swiss_standings_context(
                SimpleNamespace(designer_state=None, format="swiss"), no_games
            )
        )
        self.assertIsNone(
            swiss_standings_context(
                SimpleNamespace(designer_state=None, format="6_2"), games
            )
        )
        state = SimpleNamespace(state_data=[])
        self.assertIsNone(
            swiss_standings_context(
                SimpleNamespace(designer_state=state, format="6_2"), games
            )
        )
        state = SimpleNamespace(state_data={"nodes": []})
        self.assertIsNone(
            swiss_standings_context(
                SimpleNamespace(designer_state=state, format="6_2"), games
            )
        )

        with patch.object(
            gamedays_hooks.designer_hooks, "swiss_standings", return_value={"ok": 1}
        ):
            state = SimpleNamespace(state_data={"swiss": {"rounds": 2}})
            self.assertEqual(
                swiss_standings_context(
                    SimpleNamespace(designer_state=state, format="6_2"), games
                ),
                {"ok": 1},
            )

    # query-assertion-exempt: hook branch test for unconfigured and failing Swiss services
    def test_hook_returns_none_without_config_or_when_standings_fail(self):
        gameday = SimpleNamespace(pk=1)
        with patch.object(gamedays_hooks, "SwissTournamentService") as service_cls:
            service_cls.return_value.get_config.return_value = None
            self.assertIsNone(gamedays_hooks.swiss_standings(gameday))

            service_cls.return_value.get_config.return_value = {"rounds": 2}
            service_cls.return_value.standings.side_effect = SwissTournamentError("bad")
            self.assertIsNone(gamedays_hooks.swiss_standings(gameday))
