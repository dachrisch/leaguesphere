"""The new team edit page at /club/<slug>/team/<pk>/edit/."""

from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from access.service.rollout import set_rollout
from access.tests.world import World
from gamedays.models import Permissions, UserPermissions, UserProfile
from gamedays.tests.setup_factories.factories import TeamFactory
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from teammanager.team_edit import _legacy_manages_team


@override_settings(AUTHZ_CONTEXT=True)
class TeamEditTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        w = cls.w
        cls.la = w.user_with("edit-la", preset="LEAGUE_ADMIN", league=w.a).user
        cls.cm = w.user_with("edit-cm", preset="CLUB_MANAGER", club=w.club_a).user
        cls.tm = w.user_with("edit-tm", preset="TEAM_MANAGER", team=w.x).user
        cls.other_tm = w.user_with(
            "edit-other-tm", preset="TEAM_MANAGER", team=w.y
        ).user
        cls.regular = User.objects.create_user("edit-regular")
        cls.legacy = User.objects.create_user("edit-legacy")
        profile = UserProfile.objects.create(user=cls.legacy, team=w.x)
        permission, _ = Permissions.objects.get_or_create(name="Teammanager")
        UserPermissions.objects.create(permission=permission, user=profile)
        cls.w.club_a.slug = "world-club-a"
        cls.w.club_a.save(update_fields=["slug"])
        from gamedays.models import SeasonLeagueTeam

        cls.sg = TeamFactory(
            name="SG Edit", description="SG Edit", is_sg=True, category="women"
        )
        cls.sg.sg_clubs.add(w.club_a, w.club_b)
        SeasonLeagueTeam.objects.get(season=w.season, league=w.a).teams.add(cls.sg)
        cls.w.x.refresh_from_db()

    def setUp(self):
        pin_request_path_caches()
        set_rollout(league="all", area="all", mode="on")

    def url(self, team=None, club=None):
        team = team or self.w.x
        club = club or (team.club or self.w.club_a)
        return reverse("team-edit", kwargs={"slug": club.slug, "pk": team.pk})

    def data(self, **overrides):
        data = {
            "display_name": "Neues Brand",
            "club": self.w.club_b.pk,
            "association": self.w.x.association_id or "",
            "category": "women",
        }
        data.update(overrides)
        return data

    # query-assertion-exempt: access outcome; page queries covered by test_page_query_count_is_flat
    def test_access_matrix(self):
        assert self.client.get(self.url()).status_code == 302
        for user, expected in (
            (self.la, 200),
            (self.cm, 200),
            (self.tm, 200),
            (self.other_tm, 403),
            (self.regular, 403),
        ):
            self.client.force_login(user)
            pin_request_path_caches()
            assert self.client.get(self.url()).status_code == expected, user

    # query-assertion-exempt: template content outcome
    def test_form_only_lists_editable_fields_and_displays_the_rest(self):
        self.client.force_login(self.la)
        response = self.client.get(self.url())
        content = response.content.decode()
        assert response.status_code == 200
        for field in ("logo", "display_name", "association", "club", "category"):
            assert f'name="{field}"' in content
        for field in ("name", "description", "location"):
            assert f'name="{field}"' not in content
        assert "Team bearbeiten" in content
        assert "X" in content
        assert "teammanager.team_edit." not in content

    # query-assertion-exempt: form validation outcome
    def test_post_updates_editable_fields_and_redirects_to_team_dashboard(self):
        self.client.force_login(self.la)
        response = self.client.post(
            self.url(), self.data(display_name="X Brand", category="women")
        )
        assert response.status_code == 302
        self.w.x.refresh_from_db()
        assert self.w.x.display_name == "X Brand"
        assert self.w.x.category == "women"
        assert self.w.x.club_id == self.w.club_b.pk
        assert response["Location"] == reverse(
            "club-team-dashboard",
            kwargs={"slug": self.w.club_b.slug, "pk": self.w.x.pk},
        )

    # query-assertion-exempt: form validation outcome
    def test_invalid_post_keeps_the_page_and_the_team(self):
        self.client.force_login(self.la)
        response = self.client.post(self.url(), self.data(display_name="x" * 300))
        assert response.status_code == 200
        self.w.x.refresh_from_db()
        assert self.w.x.club_id == self.w.club_a.pk
        assert response.context["form"].errors

    # query-assertion-exempt: write refusal outcome
    def test_post_is_rechecked_and_refused_outside_the_team(self):
        self.client.force_login(self.regular)
        assert self.client.post(self.url(), self.data()).status_code == 403

    # query-assertion-exempt: write refusal outcome
    def test_post_rechecks_a_stale_allow(self):
        self.client.force_login(self.la)
        with mock.patch(
            "teammanager.team_edit.TeamEditView._allowed", return_value=False
        ):
            assert self.client.post(self.url(), self.data()).status_code == 403

    # query-assertion-exempt: error outcome
    def test_wrong_club_slug_and_unknown_ids_404(self):
        self.client.force_login(self.la)
        assert self.client.get(self.url(club=self.w.club_b)).status_code == 404
        assert (
            self.client.get(
                reverse("team-edit", kwargs={"slug": self.w.club_a.slug, "pk": 99999})
            ).status_code
            == 404
        )
        assert (
            self.client.get(
                reverse("team-edit", kwargs={"slug": "missing", "pk": self.w.x.pk})
            ).status_code
            == 404
        )

    # query-assertion-exempt: branch outcome for the SG club field
    def test_sg_team_has_the_club_field_disabled(self):
        self.client.force_login(self.la)
        response = self.client.get(self.url(team=self.sg, club=self.w.club_a))
        assert response.status_code == 200
        assert response.context["form"].fields["club"].disabled is True
        assert response.context["form"].fields["club"].required is False
        content = response.content.decode()
        assert "Mitgliedsvereine" in content
        assert "World Club A" in content and "World Club B" in content

    # query-assertion-exempt: legacy helper outcome
    def test_legacy_manages_team_truth_table(self):
        from types import SimpleNamespace

        anonymous = SimpleNamespace(is_authenticated=False)
        assert _legacy_manages_team(anonymous, self.w.x) is False
        assert _legacy_manages_team(self.tm, self.w.x) is False
        assert _legacy_manages_team(self.regular, self.w.x) is False
        member = User.objects.create_user("edit-member-profile")
        UserProfile.objects.create(user=member, team=self.w.x)
        assert _legacy_manages_team(member, self.w.x) is False
        assert _legacy_manages_team(self.legacy, self.w.x) is True
        superuser = SimpleNamespace(is_authenticated=True, is_superuser=True)
        assert _legacy_manages_team(superuser, self.w.x) is True

    # query-assertion-exempt: legacy branch covered by the page itself
    def test_legacy_manager_keeps_access_when_the_area_is_off(self):
        set_rollout(league="all", area="rosters", mode="off")
        self.client.force_login(self.legacy)
        assert self.client.get(self.url()).status_code == 200

    # query-assertion-exempt: write outcome for the editable logo field
    def test_post_uploads_a_new_logo(self):
        import io
        import shutil
        import tempfile

        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image

        media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media_root, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=media_root)
        override.enable()
        self.addCleanup(override.disable)
        buffer = io.BytesIO()
        Image.new("RGB", (1, 1), (255, 0, 0)).save(buffer, format="PNG")
        self.client.force_login(self.la)
        response = self.client.post(
            self.url(),
            self.data(logo=SimpleUploadedFile("logo.png", buffer.getvalue())),
        )
        assert response.status_code == 302
        self.w.x.refresh_from_db()
        assert self.w.x.logo
        assert self.w.x.logo.name.startswith("teammanager/logos/")

    # query-assertion-exempt: template content outcome
    def test_cancel_url_and_english_page(self):
        self.client.force_login(self.cm)
        response = self.client.get(self.url(), HTTP_ACCEPT_LANGUAGE="en")
        content = response.content.decode()
        assert "Edit team" in content
        assert "Save" in content
        assert "teammanager.team_edit." not in content

    # query-assertion-exempt: the page's cost is a flat query count, pinned here
    def test_page_query_count_is_flat(self):
        self.client.force_login(self.cm)
        pin_request_path_caches()
        self.client.get(self.url())  # warm rollout/path caches
        with self.assertNumQueries(15):
            response = self.client.get(self.url())
        assert response.status_code == 200

    # query-assertion-exempt: branch outcome for a club change to no club
    def test_cancel_url_falls_back_without_canonical_club(self):
        from django.test import RequestFactory
        from teammanager.team_edit import TeamEditView

        view = TeamEditView()
        view.request = RequestFactory().get("/")
        team = self.w.x
        team.club = None
        assert view._cancel_url(team) == reverse("teammanager")
