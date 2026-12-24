"""Club profile edit UI, logo upload, audit diff and homepage validation (#3264)."""

import io
import shutil
import tempfile
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from access.models import SYSTEM, Grant
from access.service.rollout import set_rollout
from access.tests.world import World
from gamedays.models import (
    Association,
    Club,
    ClubHistoryEntry,
    SeasonLeagueTeam,
)
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    SeasonFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from teammanager.views import ClubForm


def png_upload(name="club.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (2, 2), (0, 128, 0)).save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class ClubEditTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.club = cls.w.club_a
        cls.other_club = cls.w.club_b
        cls.association = Association.objects.create(
            abbr="BHV", name="Bayerischer Verband"
        )
        cls.other_association = Association.objects.create(
            abbr="LV", name="Anderer Verband"
        )
        Club.objects.filter(pk=cls.club.pk).update(
            homepage="https://old.example",
            street="Alte Str. 1",
            postal_code="86150",
            city="Augsburg",
            country="Deutschland",
            venue_name="Altes Stadion",
            venue_street="Alte Allee 2",
            venue_postal_code="86159",
            venue_city="Augsburg",
            venue_country="Deutschland",
            association=cls.association,
        )
        cls.club.refresh_from_db()
        cls.staff = User.objects.create_user("club-edit-staff", is_staff=True)
        cls.regular = User.objects.create_user("club-edit-regular")
        cls.la = User.objects.create_user("club-edit-la")
        Grant.objects.grant(cls.la, preset="LEAGUE_ADMIN", league=cls.w.a, by=SYSTEM)
        cls.other_la = User.objects.create_user("club-edit-other-la")
        Grant.objects.grant(
            cls.other_la, preset="LEAGUE_ADMIN", league=cls.w.b, by=SYSTEM
        )
        cls.manager = User.objects.create_user("club-edit-manager")
        Grant.objects.grant(
            cls.manager, preset="CLUB_MANAGER", club=cls.club, by=SYSTEM
        )
        cls.other_manager = User.objects.create_user("club-edit-other-manager")
        Grant.objects.grant(
            cls.other_manager, preset="CLUB_MANAGER", club=cls.other_club, by=SYSTEM
        )

    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)
        media_override = override_settings(MEDIA_ROOT=self.media_root)
        media_override.enable()
        self.addCleanup(media_override.disable)
        pin_request_path_caches()
        self.club.refresh_from_db()
        self.other_club.refresh_from_db()

    def url(self, club=None):
        return reverse("club-edit", kwargs={"slug": (club or self.club).slug})

    def detail_url(self, club=None):
        return reverse("club-detail", kwargs={"slug": (club or self.club).slug})

    def form_data(self, **overrides):
        data = {
            "name": self.club.name,
            "homepage": "https://new.example",
            "street": "Neue Str. 3",
            "postal_code": "86151",
            "city": "Augsburg",
            "country": "Deutschland",
            "venue_name": "Neues Stadion",
            "venue_street": "Neue Allee 4",
            "venue_postal_code": "86160",
            "venue_city": "Augsburg",
            "venue_country": "Deutschland",
            "association": self.other_association.pk,
        }
        data.update(overrides)
        return data

    def on(self):
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        set_rollout(league=self.w.b, area="gamedays", mode="on")


class ClubEditAccessTest(ClubEditTestBase):
    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: access matrix outcome
    def test_access_matrix_anonymous_regular_staff_league_admin_and_managers(self):
        self.on()
        self.client.force_login(self.manager)
        assert self.client.get(self.url()).status_code == 200
        assert self.client.get(self.url(self.other_club)).status_code == 403

        self.client.force_login(self.la)
        assert self.client.get(self.url()).status_code == 200
        assert self.client.get(self.url(self.other_club)).status_code == 403

        self.client.force_login(self.other_la)
        assert self.client.get(self.url()).status_code == 403

        self.client.force_login(self.other_manager)
        assert self.client.get(self.url()).status_code == 403

        self.client.force_login(self.regular)
        assert self.client.get(self.url()).status_code == 403

        self.client.logout()
        response = self.client.get(self.url())
        assert response.status_code == 302
        assert response["Location"].startswith(reverse("login"))

        # staff is the legacy answer while the area is off
        set_rollout(league=self.w.a, area="gamedays", mode="off")
        self.client.force_login(self.staff)
        assert self.client.get(self.url()).status_code == 200

    # query-assertion-exempt: access refusal on a write
    def test_direct_post_by_another_manager_is_refused_and_changes_nothing(self):
        self.on()
        self.client.force_login(self.other_manager)
        response = self.client.post(
            self.url(), self.form_data(name="Hijacked"), HTTP_ACCEPT="text/html"
        )
        assert response.status_code == 403
        self.client.force_login(self.regular)
        assert (
            self.client.post(self.url(), self.form_data(name="Hijacked")).status_code
            == 403
        )
        self.club.refresh_from_db()
        assert self.club.name == "World Club A"
        assert not ClubHistoryEntry.objects.filter(club=self.club).exists()

    # query-assertion-exempt: server-side write recheck outcome
    def test_post_rechecks_permission_before_saving(self):
        from unittest import mock

        from teammanager.views import ClubEditView

        self.client.force_login(self.staff)
        with mock.patch.object(ClubEditView, "_allowed", return_value=False):
            response = self.client.post(self.url(), self.form_data(name="Hijacked"))
        assert response.status_code == 403
        self.club.refresh_from_db()
        assert self.club.name == "World Club A"
        assert not ClubHistoryEntry.objects.filter(club=self.club).exists()

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: edit POST outcome
    def test_posted_other_ids_are_ignored_and_own_club_is_saved(self):
        self.on()
        self.client.force_login(self.manager)
        data = self.form_data(
            club=self.other_club.pk,
            id=self.other_club.pk,
            pk=self.other_club.pk,
            slug=self.other_club.slug,
        )
        response = self.client.post(self.url(), data)
        assert response.status_code == 302
        self.club.refresh_from_db()
        self.other_club.refresh_from_db()
        assert self.club.homepage == "https://new.example"
        assert self.other_club.homepage == ""

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: active-league regression outcome
    def test_edit_and_club_links_ignore_another_active_league(self):
        self.on()
        self.client.force_login(self.manager)
        session = self.client.session
        session["active_league"] = self.w.b.pk
        session.save()

        assert self.client.get(self.url()).status_code == 200
        detail = self.client.get(self.detail_url()).content.decode()
        assert self.url() in detail
        assert reverse("club-history", kwargs={"slug": self.club.slug}) in detail
        assert (
            self.client.get(
                reverse("club-history", kwargs={"slug": self.club.slug})
            ).status_code
            == 200
        )
        response = self.client.post(
            self.url(), self.form_data(homepage="https://active.example")
        )
        assert response.status_code == 302
        self.club.refresh_from_db()
        assert self.club.homepage == "https://active.example"

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: conditional link content
    def test_club_page_shows_edit_link_only_to_people_who_may_edit(self):
        self.on()
        self.client.get(self.detail_url())
        anonymous = self.client.get(self.detail_url()).content.decode()
        assert self.url() not in anonymous
        self.client.force_login(self.regular)
        assert self.url() not in self.client.get(self.detail_url()).content.decode()
        self.client.force_login(self.manager)
        assert self.url() in self.client.get(self.detail_url()).content.decode()
        self.client.force_login(self.other_manager)
        assert self.url() not in self.client.get(self.detail_url()).content.decode()

    # query-assertion-exempt: 404 rule
    def test_unknown_club_is_404_for_signed_in_staff(self):
        self.client.force_login(self.staff)
        response = self.client.get(
            reverse("club-edit", kwargs={"slug": "does-not-exist"})
        )
        assert response.status_code == 404


class ClubEditWriteTest(ClubEditTestBase):
    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: successful edit writes club and audit entry
    def test_edit_saves_all_fields_logo_and_records_history_diff(self):
        self.on()
        old_stamp = timezone.now() - timedelta(days=1)
        Club.objects.filter(pk=self.club.pk).update(updated_at=old_stamp)
        self.client.force_login(self.manager)
        response = self.client.post(self.url(), self.form_data(logo=png_upload()))
        assert response.status_code == 302
        assert response["Location"] == self.detail_url()
        self.club.refresh_from_db()
        assert self.club.name == "World Club A"
        assert self.club.homepage == "https://new.example"
        assert self.club.street == "Neue Str. 3"
        assert self.club.postal_code == "86151"
        assert self.club.city == "Augsburg"
        assert self.club.country == "Deutschland"
        assert self.club.venue_name == "Neues Stadion"
        assert self.club.venue_street == "Neue Allee 4"
        assert self.club.venue_postal_code == "86160"
        assert self.club.venue_city == "Augsburg"
        assert self.club.venue_country == "Deutschland"
        assert self.club.association == self.other_association
        assert self.club.logo
        assert self.club.logo.name.startswith("teammanager/club_logos/")
        assert self.club.logo.storage.exists(self.club.logo.name)
        assert self.club.updated_at > old_stamp

        entry = ClubHistoryEntry.objects.get(club=self.club)
        assert entry.action == "updated"
        assert entry.actor == self.manager
        assert entry.note
        changes = entry.changes
        assert changes["homepage"] == {
            "old": "https://old.example",
            "new": "https://new.example",
        }
        assert changes["street"] == {"old": "Alte Str. 1", "new": "Neue Str. 3"}
        assert changes["venue_name"] == {
            "old": "Altes Stadion",
            "new": "Neues Stadion",
        }
        assert changes["association"] == {
            "old": "Bayerischer Verband",
            "new": "Anderer Verband",
        }
        assert changes["logo"]["old"] == ""
        assert changes["logo"]["new"].startswith("teammanager/club_logos/")
        assert "name" not in changes and "slug" not in changes

    # query-assertion-exempt: valid staff edit outcome
    def test_staff_edit_works_with_the_area_off_and_records_staff_actor(self):
        set_rollout(league=self.w.a, area="gamedays", mode="off")
        self.client.force_login(self.staff)
        response = self.client.post(
            self.url(), self.form_data(homepage="https://staff.example")
        )
        assert response.status_code == 302
        self.club.refresh_from_db()
        assert self.club.homepage == "https://staff.example"
        entry = ClubHistoryEntry.objects.get(club=self.club)
        assert entry.actor == self.staff
        assert entry.changes["homepage"]["new"] == "https://staff.example"

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: logo old-value behavior
    def test_edit_without_logo_keeps_the_old_logo(self):
        self.club.logo.save("old.png", png_upload("old.png"), save=True)
        old_name = self.club.logo.name
        self.on()
        self.client.force_login(self.manager)
        response = self.client.post(
            self.url(), self.form_data(homepage="https://keep.example")
        )
        assert response.status_code == 302
        self.club.refresh_from_db()
        assert self.club.logo.name == old_name
        assert self.club.logo.storage.exists(old_name)
        entry = ClubHistoryEntry.objects.get(club=self.club)
        assert "logo" not in entry.changes

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: invalid upload outcome
    def test_invalid_logo_is_rejected_and_old_logo_is_unchanged(self):
        self.club.logo.save("old.png", png_upload("old.png"), save=True)
        old_name = self.club.logo.name
        self.on()
        self.client.force_login(self.manager)
        bad = SimpleUploadedFile("bad.txt", b"not an image", content_type="text/plain")
        response = self.client.post(self.url(), self.form_data(logo=bad))
        assert response.status_code == 200
        assert response.context["form"].errors["logo"]
        self.club.refresh_from_db()
        assert self.club.logo.name == old_name
        assert not ClubHistoryEntry.objects.filter(club=self.club).exists()

    # query-assertion-exempt: homepage rejection outcome
    def test_homepage_rejects_non_http_schemes_on_post_and_model_paths(self):
        self.client.force_login(self.staff)
        for value in (
            "javascript:alert(1)",
            "data:text/html,<h1>x</h1>",
            "ftp://example.org/club",
        ):
            response = self.client.post(self.url(), self.form_data(homepage=value))
            assert response.status_code == 200
            assert "homepage" in response.context["form"].errors
        self.club.refresh_from_db()
        assert self.club.homepage == "https://old.example"
        assert not ClubHistoryEntry.objects.filter(club=self.club).exists()
        with self.assertRaises(ValidationError):
            Club.objects.create(name="Bad Homepage", homepage="javascript:alert(1)")
        bad = Club(name="Bad Clean", homepage="data:text/html,x")
        with self.assertRaises(ValidationError):
            bad.full_clean()

    # query-assertion-exempt: form helper validation only
    def test_club_form_accepts_http_and_https_and_blank(self):
        for value in ("", "http://example.org", "https://example.org/x"):
            form = ClubForm(
                data={
                    "name": self.club.name,
                    "homepage": value,
                    "street": "",
                    "postal_code": "",
                    "city": "",
                    "country": "",
                    "venue_name": "",
                    "venue_street": "",
                    "venue_postal_code": "",
                    "venue_city": "",
                    "venue_country": "",
                    "association": "",
                },
                instance=Club.objects.get(pk=self.club.pk),
            )
            assert form.is_valid(), (value, form.errors)


class ClubDetailSlugAndVenueTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        from gamedays.models import League, Team

        cls.club = Club.objects.create(
            name="Slug Club", venue_name="Waldstadion", venue_street="Birkenallee 9"
        )
        cls.league = League.objects.create(name="Slug Liga")
        cls.season_old = SeasonFactory(name="2024")
        cls.season_new = SeasonFactory(name="2026")
        cls.team = Team.objects.create(
            name="Slug Team",
            description="Slug Team",
            location="x",
            club=cls.club,
        )
        old_row = SeasonLeagueTeam.objects.create(
            season=cls.season_old, league=cls.league
        )
        old_row.teams.add(cls.team)
        new_row = SeasonLeagueTeam.objects.create(
            season=cls.season_new, league=cls.league
        )
        new_row.teams.add(cls.team)
        GamedayFactory(
            season=cls.season_new,
            league=cls.league,
            address="Waldstadion, Eingang Nord",
        )
        GamedayFactory(
            season=cls.season_new,
            league=cls.league,
            address="Birkenallee 9, 12345 Stadt",
        )

    # query-assertion-exempt: venue/slug outcome; flat page query budget pinned in test_club_detail.py
    def test_club_page_metrics_use_the_newest_season_and_venue_name_or_street(self):
        response = self.client.get(
            reverse("club-detail", kwargs={"slug": self.club.slug})
        )
        assert response.status_code == 200
        assert response.context["club_season"].pk == self.season_new.pk
        assert response.context["metrics"]["gamedays_hosted"] == 2


class ClubEditFeedbackTest(ClubEditTestBase):
    """Contact/social fields, bootstrap form, buttons and league badges."""

    # query-assertion-exempt: form outcome/template shape; page budget pinned by club page tests
    def test_contact_fields_are_saved_and_audited(self):
        self.client.force_login(self.staff)
        response = self.client.post(
            self.url(),
            self.form_data(
                email="info@world.example",
                facebook="https://facebook.com/world",
                instagram="https://instagram.com/world",
                youtube="https://youtube.com/world",
            ),
        )

        assert response.status_code == 302
        self.club.refresh_from_db()
        assert self.club.email == "info@world.example"
        assert self.club.facebook == "https://facebook.com/world"
        assert self.club.instagram == "https://instagram.com/world"
        assert self.club.youtube == "https://youtube.com/world"
        entry = ClubHistoryEntry.objects.filter(
            club=self.club, action="updated"
        ).first()
        assert {"email", "facebook", "instagram", "youtube"} <= set(entry.changes)
        detail = self.client.get(self.detail_url()).content.decode()
        assert "mailto:info@world.example" in detail
        assert "https://facebook.com/world" in detail
        assert "https://instagram.com/world" in detail
        assert "https://youtube.com/world" in detail

    # query-assertion-exempt: form outcome/template shape; page budget pinned by club page tests
    def test_invalid_social_url_is_rejected(self):
        self.client.force_login(self.staff)
        response = self.client.post(
            self.url(),
            self.form_data(facebook="javascript:alert(1)"),
        )

        assert response.status_code == 200
        self.club.refresh_from_db()
        assert self.club.facebook == ""

    # query-assertion-exempt: form outcome/template shape; page budget pinned by club page tests
    def test_form_uses_bootstrap_inputs_buttons_and_league_badges(self):
        self.client.force_login(self.staff)
        response = self.client.get(self.url())
        content = response.content.decode()

        assert response.status_code == 200
        assert "form-control" in content
        assert 'name="email"' in content
        assert 'name="facebook"' in content
        assert 'name="instagram"' in content
        assert 'name="youtube"' in content
        assert "btn btn-success" in content
        assert "flex: 0 0 80%;" in content
        assert "btn btn-danger" in content
        assert "flex: 1 1 auto;" in content
        assert "badge bg-secondary" in content
        assert ">A</span>" in content
