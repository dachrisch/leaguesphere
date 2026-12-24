"""Stored logo path resolution: team logo, club logo fallback, no dead URL."""

import tempfile
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase

from gamedays.service.logos import resolve_team_logo_path


class TestTeamLogoPath(SimpleTestCase):
    def test_existing_team_logo_wins_over_club_logo(self):
        with tempfile.TemporaryDirectory() as media_root:
            Path(media_root, "team.png").write_bytes(b"png")
            Path(media_root, "club.png").write_bytes(b"png")
            with self.settings(MEDIA_ROOT=media_root):
                assert resolve_team_logo_path("team.png", "club.png") == "team.png"

    def test_missing_team_logo_falls_back_to_existing_club_logo(self):
        with tempfile.TemporaryDirectory() as media_root:
            Path(media_root, "club.png").write_bytes(b"png")
            with self.settings(MEDIA_ROOT=media_root):
                assert resolve_team_logo_path("missing.png", "club.png") == "club.png"

    def test_missing_team_logo_without_club_logo_is_none(self):
        with tempfile.TemporaryDirectory() as media_root:
            with self.settings(MEDIA_ROOT=media_root):
                assert resolve_team_logo_path("missing.png", "missing.png") is None

    def test_sg_never_falls_back_to_club_logo(self):
        with tempfile.TemporaryDirectory() as media_root:
            Path(media_root, "club.png").write_bytes(b"png")
            with self.settings(MEDIA_ROOT=media_root):
                assert (
                    resolve_team_logo_path("missing.png", "club.png", is_sg=True)
                    is None
                )

    def test_empty_paths_resolve_to_none(self):
        assert resolve_team_logo_path(None, "") is None
        assert resolve_team_logo_path("", None, is_sg=True) is None

    def test_storage_errors_are_treated_as_missing(self):
        with mock.patch(
            "gamedays.service.logos.default_storage.exists",
            side_effect=OSError("disk"),
        ):
            assert resolve_team_logo_path("team.png", "club.png") is None
