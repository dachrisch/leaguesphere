"""The liveticker only serves logo files that exist and falls back to the club logo."""

import tempfile
from pathlib import Path

from django.conf import settings
from django.test import TestCase

from gamedays.tests.setup_factories.factories import ClubFactory
from liveticker.service.liveticker_service import LivetickerService
from liveticker.tests.event_feed_support import make_live_game


def _entry(payload, game_id):
    return next(item for item in payload if item["gameId"] == game_id)


def _write_media(media_root, relative_path):
    path = Path(media_root, relative_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"png")


class TestLivetickerTeamLogos(TestCase):
    # query-assertion-exempt: logo payload outcome; the flat query budget is covered in TestLivetickerQueryBudget
    def test_dead_team_logo_path_is_returned_as_none(self):
        game, home, _away = make_live_game("logo-dead")
        home.logo = "teammanager/logos/missing.png"
        home.save()

        payload = LivetickerService([], [], [game.gameday_id]).get_liveticker_as_json()

        assert _entry(payload, game.pk)["home"]["logo"] is None

    # query-assertion-exempt: logo payload outcome; the flat query budget is covered in TestLivetickerQueryBudget
    def test_existing_team_logo_file_is_served(self):
        with tempfile.TemporaryDirectory() as media_root:
            _write_media(media_root, "teammanager/logos/home.png")
            with self.settings(MEDIA_ROOT=media_root):
                game, home, _away = make_live_game("logo-present")
                home.logo = "teammanager/logos/home.png"
                home.save()

                payload = LivetickerService(
                    [], [], [game.gameday_id]
                ).get_liveticker_as_json()

                assert _entry(payload, game.pk)["home"]["logo"] == (
                    f"{settings.MEDIA_URL}teammanager/logos/home.png"
                )

    # query-assertion-exempt: logo payload outcome; the flat query budget is covered in TestLivetickerQueryBudget
    def test_missing_team_logo_falls_back_to_club_logo(self):
        with tempfile.TemporaryDirectory() as media_root:
            _write_media(media_root, "teammanager/club_logos/club.png")
            with self.settings(MEDIA_ROOT=media_root):
                club = ClubFactory(name="Logo Fallback Club")
                club.logo = "teammanager/club_logos/club.png"
                club.save()
                game, home, _away = make_live_game("logo-club-fallback")
                home.club = club
                home.logo = "teammanager/logos/missing.png"
                home.save()

                payload = LivetickerService(
                    [], [], [game.gameday_id]
                ).get_liveticker_as_json()

                assert _entry(payload, game.pk)["home"]["logo"] == (
                    f"{settings.MEDIA_URL}teammanager/club_logos/club.png"
                )

    # query-assertion-exempt: empty-list branch; no query budget at issue
    def test_empty_logo_list_is_a_noop(self):
        service = object.__new__(LivetickerService)

        service._apply_team_logos([])
