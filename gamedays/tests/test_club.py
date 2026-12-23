"""Club identity: the Verein a team belongs to (issue #3240)."""

import tempfile
from pathlib import Path
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import SimpleTestCase, TestCase

from gamedays.models import Club, Team, TeamCategory
from gamedays.tests.setup_factories.factories import (
    AssociationFactory,
    ClubFactory,
    TeamFactory,
)
from gamedays.validators import validate_club_homepage


def write_logo(root, name):
    path = Path(root) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"image")
    return name


class TestClub(TestCase):
    def test_slug_is_derived_from_the_name(self):
        with self.assertNumQueries(1):
            club = Club.objects.create(name="Augsburg Centurions")

        assert club.slug == "augsburg-centurions"
        assert str(club) == "Augsburg Centurions"

    def test_an_explicit_slug_is_kept(self):
        with self.assertNumQueries(1):
            club = Club.objects.create(name="Augsburg Centurions", slug="ac")

        assert club.slug == "ac"

    def test_club_is_public_identity_not_a_league_row(self):
        with self.assertNumQueries(1):
            club = Club.objects.create(name="No League Club")

        assert club.association_id is None
        assert not hasattr(club, "league_id")

    def test_homepage_must_be_http_or_https(self):
        with self.assertNumQueries(1):
            club = Club.objects.create(
                name="Valid Homepage", homepage="https://example.com"
            )
        assert club.homepage == "https://example.com"

        with self.assertNumQueries(0):
            with self.assertRaises(ValidationError):
                Club.objects.create(name="Bad Homepage", homepage="ftp://example.com")


class TestClubHomepageValidator(SimpleTestCase):
    def test_empty_homepage_is_allowed(self):
        validate_club_homepage("")

    def test_http_and_https_homepages_are_allowed(self):
        validate_club_homepage("http://example.com")
        validate_club_homepage("https://example.com/path?q=1")

    def test_other_schemes_are_rejected(self):
        with self.assertRaises(ValidationError):
            validate_club_homepage("ftp://example.com")
        with self.assertRaises(ValidationError):
            validate_club_homepage("javascript:alert(1)")

    def test_protocol_relative_url_is_rejected(self):
        with self.assertRaises(ValidationError):
            validate_club_homepage("//example.com")


class TestTeamClubDisplay(TestCase):
    def setUp(self):
        self.club = ClubFactory(name="Augsburg Centurions")
        self.team = TeamFactory(
            description="Augsburg Centurions U13",
            club=self.club,
            category=TeamCategory.YOUTH_U13,
        )

    def test_club_name_and_badge(self):
        with self.assertNumQueries(0):
            assert self.team.club_name == "Augsburg Centurions"
            assert self.team.category_badge == self.team.get_category_display()
            assert self.team.fan_display_name.startswith("Augsburg Centurions")

    def test_description_is_the_fallback_without_a_club(self):
        team = Team(
            name="Lonely",
            description="Lonely Team",
            location="x",
            is_sg=True,
        )

        with self.assertNumQueries(0):
            assert team.club_name == "Lonely Team"
            assert team.category_badge == ""
            assert team.fan_display_name == "Lonely Team"

    def test_display_logo_prefers_the_team_logo(self):
        with (
            tempfile.TemporaryDirectory() as media_root,
            self.settings(MEDIA_ROOT=media_root),
        ):
            self.team.logo = write_logo(media_root, "teammanager/logos/team.png")

            with self.assertNumQueries(0):
                assert self.team.display_logo.name == "teammanager/logos/team.png"

    def test_display_logo_falls_back_to_the_club_logo(self):
        with (
            tempfile.TemporaryDirectory() as media_root,
            self.settings(MEDIA_ROOT=media_root),
        ):
            self.club.logo = write_logo(media_root, "teammanager/club_logos/club.png")
            self.club.save()
            team = Team.objects.get(pk=self.team.pk)

            with self.assertNumQueries(1):  # the club FK of an unselect_related team
                assert team.display_logo.name == self.club.logo.name

    def test_a_missing_team_logo_falls_back_to_the_club_logo(self):
        with (
            tempfile.TemporaryDirectory() as media_root,
            self.settings(MEDIA_ROOT=media_root),
        ):
            self.club.logo = write_logo(media_root, "teammanager/club_logos/club.png")
            self.club.save()
            self.team.logo = "teammanager/logos/missing.png"
            team = Team.objects.get(pk=self.team.pk)

            with self.assertNumQueries(1):
                assert team.display_logo.name == self.club.logo.name

    def test_display_logo_storage_errors_are_treated_as_missing(self):
        self.team.logo = "teammanager/logos/team.png"
        self.club.logo = "teammanager/club_logos/club.png"
        self.club.save()
        team = Team.objects.get(pk=self.team.pk)

        with patch.object(default_storage, "exists", side_effect=OSError("disk")):
            with self.assertNumQueries(1):
                assert team.display_logo is None

    def test_display_logo_is_none_without_team_and_club_logo(self):
        team = Team.objects.get(pk=self.team.pk)

        with self.assertNumQueries(1):
            assert team.display_logo is None

    def test_display_logo_is_none_without_any_logo(self):
        team = TeamFactory(name="No Club Display")

        with self.assertNumQueries(0):
            assert team.display_logo is None


class TestTeamClubRequired(TestCase):
    def test_saving_a_team_without_club_creates_and_links_one(self):
        association = AssociationFactory(abbr="BHV", name="Bayerischer Verband")
        with self.assertNumQueries(
            4
        ):  # standalone club name/slug checks, insert, team insert
            team = Team.objects.create(
                name="Standalone",
                description="Standalone Team",
                location="x",
                association=association,
            )
        assert team.club_id is not None
        assert team.club.name == "Standalone Team"
        assert team.club.slug == "standalone-team"
        assert team.club.association_id == association.pk

    # query-assertion-exempt: standalone club naming uniqueness outcome
    def test_standalone_club_names_and_slugs_stay_unique(self):
        Club.objects.create(name="Standalone Team")
        Club.objects.create(name="Other Club", slug="other-team")
        team = Team.objects.create(
            name="Standalone",
            description="Standalone Team",
            location="x",
        )
        assert team.club.name.startswith("Standalone Team (")
        other = Team.objects.create(
            name="Other",
            description="Other Team",
            location="x",
        )
        assert other.club.name == "Other Team"
        assert other.club.slug == "other-team-2"

    # query-assertion-exempt: schema check constraint outcome
    def test_a_non_sg_team_cannot_be_made_clubless(self):
        team = TeamFactory(name="Schema Team", description="Schema Team")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Team.objects.filter(pk=team.pk).update(club=None)

    # query-assertion-exempt: PROTECT delete refusal outcome
    def test_a_club_with_teams_cannot_be_deleted(self):
        club = ClubFactory(name="Protected Club")
        TeamFactory(name="Protected Team", description="Protected Team", club=club)
        with self.assertRaises(ProtectedError):
            club.delete()
