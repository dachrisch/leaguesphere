"""F4: the shareable result card, its endpoint and the OG metadata."""

import datetime as dt
import io
from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from PIL import Image

from gamedays.models import Gameinfo, Gameday
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    LeagueFactory,
    TeamFactory,
    TeamLogFactory,
)
from liveticker.constants import (
    LIVETICKER_V2_GAMEDAY,
    LIVETICKER_V2_GAME,
    LIVETICKER_V2_RESULT_CARD,
)
from liveticker.service.result_card import (
    CARD_HEIGHT,
    CARD_WIDTH,
    ResultCard,
    _team_name,
    card_from_game,
    game_status,
    render_result_card,
)


def card(**overrides):
    values = {
        "home": "BBS",
        "away": "VAN",
        "home_score": 20,
        "away_score": 14,
        "status": "LIVE",
        "gameday": "Spieltag am Waldrand",
        "date": dt.date(2026, 7, 1),
        "league": "Testliga",
        "location": "Sportpark, Musterweg 1",
    }
    values.update(overrides)
    return ResultCard(**values)


class TestCardImage(SimpleTestCase):
    def test_it_is_a_1200x630_png(self):
        data = render_result_card(card())

        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        with Image.open(io.BytesIO(data)) as image:
            assert image.format == "PNG"
            assert image.size == (CARD_WIDTH, CARD_HEIGHT) == (1200, 630)

    def test_the_same_card_renders_the_same_bytes(self):
        assert render_result_card(card()) == render_result_card(card())

    def test_a_different_score_renders_different_bytes(self):
        assert render_result_card(card()) != render_result_card(card(home_score=21))

    def test_pre_start_card_renders_with_the_placeholder(self):
        data = render_result_card(
            card(home_score=None, away_score=None, status="Anstoß 15:00")
        )

        with Image.open(io.BytesIO(data)) as image:
            assert image.size == (CARD_WIDTH, CARD_HEIGHT)

    def test_a_half_entered_score_renders(self):
        data = render_result_card(card(home_score=7, away_score=None))

        assert data[:8] == b"\x89PNG\r\n\x1a\n"

    def test_long_names_are_shrunk_instead_of_overflowing(self):
        data = render_result_card(
            card(
                home="Sehr langer Mannschaftsname einer Jugendmannschaft",
                away="B",
                gameday="Ein ungewöhnlich langer Spieltagsname für die Kopfzeile",
                location="Ein sehr langer Veranstaltungsort mit Straße und Hausnummer",
            )
        )

        with Image.open(io.BytesIO(data)) as image:
            assert image.size == (CARD_WIDTH, CARD_HEIGHT)


class TestCardFromGame(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.league = LeagueFactory(name="Testliga")
        cls.gameday = GamedayFactory(
            league=cls.league,
            name="Spieltag am Waldrand",
            date=dt.date(2026, 7, 1),
            address="Sportpark, Musterweg 1",
        )
        cls.home = TeamFactory(name="BBS", description="BBS")
        cls.away = TeamFactory(name="VAN", description="VAN")

    def make_game(self, **kwargs):
        game = GameinfoFactory(gameday=self.gameday, scheduled=dt.time(15, 0), **kwargs)
        GameresultFactory(gameinfo=game, team=self.home, isHome=True, fh=14, sh=6)
        GameresultFactory(gameinfo=game, team=self.away, isHome=False, fh=7, sh=7)
        return game

    def test_status_is_the_kickoff_before_the_game(self):
        game = self.make_game()

        with self.assertNumQueries(0):
            assert game_status(game) == "Anstoß 15:00"

    def test_status_is_live_while_playing(self):
        game = self.make_game(status="1. Halbzeit")

        with self.assertNumQueries(0):
            assert game_status(game) == "LIVE"

    def test_a_start_time_makes_a_game_live_whatever_the_status_says(self):
        game = Gameinfo(
            status=Gameinfo.STATUS_PUBLISHED,
            gameStarted=dt.time(10, 0),
            scheduled=dt.time(15, 0),
        )

        with self.assertNumQueries(0):
            assert game_status(game) == "LIVE"

    def test_a_reworded_live_status_is_not_read_as_kickoff(self):
        # The exact German strings are not the contract: any status outside
        # the scheduled states means the game left the kickoff state.
        game = self.make_game(status="Läuft")

        with self.assertNumQueries(0):
            assert game_status(game) == "LIVE"

    def test_status_is_final_after_the_final_whistle(self):
        game = self.make_game(status=Gameinfo.STATUS_COMPLETED)

        with self.assertNumQueries(0):
            assert game_status(game) == "Endstand"

    def test_card_projects_names_scores_and_context(self):
        game = self.make_game()

        with self.assertNumQueries(1):
            projected = card_from_game(game)

        assert projected == ResultCard(
            home="BBS",
            away="VAN",
            home_score=20,
            away_score=14,
            status="Anstoß 15:00",
            gameday="Spieltag am Waldrand",
            date=dt.date(2026, 7, 1),
            league="Testliga",
            location="Sportpark, Musterweg 1",
        )

    def test_unresolved_slots_show_tbd_not_a_placeholder_name(self):
        game = GameinfoFactory(gameday=self.gameday, scheduled=dt.time(15, 0))
        GameresultFactory(gameinfo=game, team=None, isHome=True)
        GameresultFactory(gameinfo=game, team=None, isHome=False)

        with self.assertNumQueries(1):
            projected = card_from_game(game)

        assert projected.home == projected.away == "TBD"
        assert projected.home_score is None
        assert projected.away_score is None

    # query-assertion-exempt: pure team-name resolution, no query budget
    def test_team_name_uses_display_name_then_description(self):
        team = SimpleNamespace(
            display_name="Lichtenberg Lions U13", description="Long description"
        )

        assert _team_name(SimpleNamespace(team=team)) == "Lichtenberg Lions U13"
        team.display_name = " "
        assert _team_name(SimpleNamespace(team=team)) == "Long description"

    def test_player_names_and_pass_numbers_never_reach_the_image(self):
        plain = self.make_game()
        logged = self.make_game()
        TeamLogFactory(
            gameinfo=logged,
            team=self.home,
            sequence=1,
            half=1,
            player=7,
            event="Pass",
            input="45 Yards",
            value=0,
        )

        with self.assertNumQueries(2):
            plain_png = render_result_card(card_from_game(plain))
            logged_png = render_result_card(card_from_game(logged))

        assert plain_png == logged_png


class TestResultCardRoute(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.league = LeagueFactory(name="Testliga")
        cls.gameday = GamedayFactory(league=cls.league)
        cls.home = TeamFactory(name="BBS", description="BBS")
        cls.away = TeamFactory(name="VAN", description="VAN")
        cls.game = GameinfoFactory(
            gameday=cls.gameday, scheduled=dt.time(15, 0), status="1. Halbzeit"
        )
        cls.home_result = GameresultFactory(
            gameinfo=cls.game, team=cls.home, isHome=True, fh=14, sh=6
        )
        GameresultFactory(gameinfo=cls.game, team=cls.away, isHome=False, fh=7, sh=7)

    def setUp(self):
        # Warm the process-level caches (site menu) so counts do not depend
        # on test order.
        self.client.get(
            reverse(LIVETICKER_V2_RESULT_CARD, kwargs={"game_id": self.game.pk})
        )

    def card_url(self, game=None):
        return reverse(
            LIVETICKER_V2_RESULT_CARD, kwargs={"game_id": (game or self.game).pk}
        )

    def test_it_serves_the_png_with_cache_headers(self):
        with self.assertNumQueries(5):
            response = self.client.get(self.card_url())

        assert response.status_code == 200
        assert response["Content-Type"] == "image/png"
        assert "public" in response["Cache-Control"]
        assert response["ETag"]
        assert response["Last-Modified"]
        with Image.open(io.BytesIO(response.content)) as image:
            assert image.size == (CARD_WIDTH, CARD_HEIGHT)

    def test_a_matching_etag_is_a_304_without_rendering(self):
        etag = self.client.get(self.card_url())["ETag"]

        with self.assertNumQueries(4):
            response = self.client.get(self.card_url(), HTTP_IF_NONE_MATCH=etag)

        assert response.status_code == 304
        assert response.content == b""

    def test_if_modified_since_is_a_304(self):
        last_modified = self.client.get(self.card_url())["Last-Modified"]

        with self.assertNumQueries(4):
            response = self.client.get(
                self.card_url(), HTTP_IF_MODIFIED_SINCE=last_modified
            )

        assert response.status_code == 304

    def test_a_score_change_busts_the_etag(self):
        etag = self.client.get(self.card_url())["ETag"]
        self.home_result.fh = 21
        self.home_result.save(update_fields=["fh"])

        with self.assertNumQueries(5):
            response = self.client.get(self.card_url(), HTTP_IF_NONE_MATCH=etag)

        assert response.status_code == 200
        assert response["ETag"] != etag

    def test_a_team_rename_busts_the_etag(self):
        etag = self.client.get(self.card_url())["ETag"]
        self.home.name = "BBS Neu"
        self.home.save()

        with self.assertNumQueries(5):
            response = self.client.get(self.card_url(), HTTP_IF_NONE_MATCH=etag)

        assert response.status_code == 200
        assert response["ETag"] != etag

    def test_an_unknown_game_is_404(self):
        url = reverse(LIVETICKER_V2_RESULT_CARD, kwargs={"game_id": 999999})

        # The lookup plus the site menu rendered by the 404 page.
        with self.assertNumQueries(2):
            response = self.client.get(url)

        assert response.status_code == 404

    def test_a_draft_game_on_a_published_gameday_is_404(self):
        game = GameinfoFactory(gameday=self.gameday, status=Gameinfo.STATUS_DRAFT)
        GameresultFactory(gameinfo=game, team=self.home, isHome=True)
        GameresultFactory(gameinfo=game, team=self.away, isHome=False)

        with self.assertNumQueries(2):
            response = self.client.get(self.card_url(game))

        assert response.status_code == 404

    def test_a_league_rename_busts_the_etag(self):
        etag = self.client.get(self.card_url())["ETag"]
        self.league.name = "Neue Liga"
        self.league.save()

        with self.assertNumQueries(5):
            response = self.client.get(self.card_url(), HTTP_IF_NONE_MATCH=etag)

        assert response.status_code == 200
        assert response["ETag"] != etag

    def test_a_draft_game_is_404_for_anonymous(self):
        draft = GamedayFactory(status=Gameday.STATUS_DRAFT)
        game = GameinfoFactory(gameday=draft)
        GameresultFactory(gameinfo=game, team=self.home, isHome=True)
        GameresultFactory(gameinfo=game, team=self.away, isHome=False)

        with self.assertNumQueries(2):
            response = self.client.get(self.card_url(game))

        assert response.status_code == 404


class TestOpenGraphMetadata(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gameday = GamedayFactory()
        cls.game = GameinfoFactory(gameday=cls.gameday)

    def setUp(self):
        self.client.get(
            reverse(LIVETICKER_V2_GAMEDAY, kwargs={"gameday_id": self.gameday.pk})
        )

    def test_a_game_page_previews_its_result_card(self):
        url = reverse(
            LIVETICKER_V2_GAME,
            kwargs={"gameday_id": self.gameday.pk, "game_id": self.game.pk},
        )

        with self.assertNumQueries(3):
            response = self.client.get(url)

        html = response.content.decode()
        card_url = reverse(LIVETICKER_V2_RESULT_CARD, kwargs={"game_id": self.game.pk})
        assert (
            f'<meta property="og:image" content="http://testserver{card_url}">' in html
        )
        assert '<meta property="og:image:width" content="1200">' in html
        assert '<meta property="og:image:height" content="630">' in html
        assert f'<meta property="og:url" content="http://testserver{url}">' in html

    def test_a_draft_game_page_is_404_without_a_card_preview(self):
        draft_game = GameinfoFactory(gameday=self.gameday, status=Gameinfo.STATUS_DRAFT)
        url = reverse(
            LIVETICKER_V2_GAME,
            kwargs={"gameday_id": self.gameday.pk, "game_id": draft_game.pk},
        )

        # gameday lookup + game lookup + the 404 page's site menu
        with self.assertNumQueries(3):
            response = self.client.get(url)

        assert response.status_code == 404
        html = response.content.decode()
        card_url = reverse(LIVETICKER_V2_RESULT_CARD, kwargs={"game_id": draft_game.pk})
        assert card_url not in html
        assert "og:image:width" not in html

    def test_a_gameday_page_keeps_the_site_og_image(self):
        url = reverse(LIVETICKER_V2_GAMEDAY, kwargs={"gameday_id": self.gameday.pk})

        with self.assertNumQueries(2):
            response = self.client.get(url)

        html = response.content.decode()
        assert "football-og.jpg" in html
        assert "og:image:width" not in html
