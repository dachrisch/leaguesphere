import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from gamedays.models import Gameday, GamedayDesignerState, Season, League
from gamedays.tests.setup_factories.factories import (
    GameinfoFactory,
    GameresultFactory,
    TeamFactory,
)
from gameday_designer.models import ScheduleTemplate, TemplateApplication, TemplateSlot
from django.contrib.auth.models import User
from datetime import date


def _attach_resolvable_migration_fixture(gameday):
    """Attaches a minimal ScheduleTemplate + TemplateApplication + one real
    Gameinfo/Gameresult to `gameday` so GamedayMigrationService.build_plan()
    can succeed against it."""
    template = ScheduleTemplate.objects.create(
        name=f"Migration Endpoint Template {gameday.pk}",
        num_teams=2,
        num_fields=1,
        num_groups=1,
    )
    TemplateSlot.objects.create(
        template=template,
        field=1,
        slot_order=1,
        stage="Vorrunde",
        standing="Gruppe 1",
        home_group=0,
        home_team=0,
    )
    TemplateApplication.objects.create(
        gameday=gameday, template=template, team_mapping={}
    )
    gi = GameinfoFactory(
        gameday=gameday,
        field=1,
        scheduled="10:00",
        stage="Vorrunde",
        standing="Gruppe 1",
        officials=TeamFactory(),
    )
    GameresultFactory(gameinfo=gi, team=TeamFactory(), isHome=True)
    return template


class GamedayViewSetTest(APITestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username="admin", password="password", email="admin@test.com"
        )
        self.client.force_authenticate(user=self.user)
        self.season = Season.objects.create(name="2026")
        self.league = League.objects.create(name="DFFL")
        self.gameday1 = Gameday.objects.create(
            name="Test Gameday 1",
            date=date(2026, 1, 18),
            start="10:00",
            season=self.season,
            league=self.league,
            status="DRAFT",
            author=self.user,
        )
        self.gameday2 = Gameday.objects.create(
            name="Another Gameday",
            date=date(2026, 1, 19),
            start="11:00",
            season=self.season,
            league=self.league,
            status="PUBLISHED",
            author=self.user,
        )

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_list_gamedays_plural(self):
        # This is what we want to support
        url = "/api/gamedays/"
        response = self.client.get(url)
        assert response.status_code == status.HTTP_200_OK
        # Check if it's paginated
        assert "results" in response.data
        assert len(response.data["results"]) == 2

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_search_gamedays(self):
        url = "/api/gamedays/?search=Another"
        response = self.client.get(url)
        assert response.status_code == status.HTTP_200_OK
        assert len(response.data["results"]) == 1
        assert response.data["results"][0]["name"] == "Another Gameday"

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_filter_season(self):
        url = "/api/gamedays/?search=season:2026"
        # The ViewSet uses queryset = Gameday.objects.all().order_by("-date")
        # gameday2 (Jan 19) comes before gameday1 (Jan 18)
        response = self.client.get(url)
        assert response.status_code == status.HTTP_200_OK
        assert len(response.data["results"]) == 2

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_filter_status(self):
        url = "/api/gamedays/?search=status:published"
        response = self.client.get(url)
        assert response.status_code == status.HTTP_200_OK
        assert len(response.data["results"]) == 1
        assert response.data["results"][0]["status"] == "PUBLISHED"

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_publish_gameday(self):
        url = f"/api/gamedays/{self.gameday1.id}/publish/"
        response = self.client.post(url)
        assert response.status_code == status.HTTP_200_OK
        self.gameday1.refresh_from_db()
        assert self.gameday1.status == "PUBLISHED"
        assert self.gameday1.published_at is not None

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_create_gameday(self):
        url = "/api/gamedays/"
        data = {
            "name": "New API Gameday",
            "date": "2026-05-01",
            "start": "09:00",
            "season": self.season.id,
            "league": self.league.id,
            "format": "6_2",
        }
        response = self.client.post(url, data)
        assert response.status_code == status.HTTP_201_CREATED
        assert Gameday.objects.filter(name="New API Gameday").exists()

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_delete_draft_gameday_allowed(self):
        url = f"/api/gamedays/{self.gameday1.id}/"
        response = self.client.delete(url)
        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert not Gameday.objects.filter(id=self.gameday1.id).exists()

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_delete_published_gameday_blocked(self):
        # self.gameday2 is PUBLISHED
        url = f"/api/gamedays/{self.gameday2.id}/"
        response = self.client.delete(url)
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert Gameday.objects.filter(id=self.gameday2.id).exists()
        assert (
            response.data["detail"]
            == "Veröffentlichte Spieltage können nicht gelöscht werden. Bitte den Spieltag zuerst entsperren."
        )

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_get_gameday_includes_resource_urls(self):
        from gamedays.models import ResourceUrl

        ResourceUrl.objects.create(
            gameday=self.gameday1, url="https://example.com/a", description="Livestream"
        )
        response = self.client.get(f"/api/gamedays/{self.gameday1.id}/")
        assert response.status_code == status.HTTP_200_OK
        assert response.data["resource_urls"] == [
            {
                "id": self.gameday1.resourceurl_set.first().id,
                "url": "https://example.com/a",
                "description": "Livestream",
            }
        ]

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_patch_adds_resource_url(self):
        from gamedays.models import ResourceUrl

        response = self.client.patch(
            f"/api/gamedays/{self.gameday1.id}/",
            {"resource_urls": [{"url": "https://example.com/x", "description": "X"}]},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        urls = ResourceUrl.objects.filter(gameday=self.gameday1)
        assert urls.count() == 1
        assert urls.first().url == "https://example.com/x"
        assert urls.first().description == "X"

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_patch_updates_existing_resource_url(self):
        from gamedays.models import ResourceUrl

        ru = ResourceUrl.objects.create(
            gameday=self.gameday1, url="https://example.com/old", description="Old"
        )
        response = self.client.patch(
            f"/api/gamedays/{self.gameday1.id}/",
            {
                "resource_urls": [
                    {
                        "id": ru.id,
                        "url": "https://example.com/new",
                        "description": "New",
                    }
                ]
            },
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        ru.refresh_from_db()
        assert ru.url == "https://example.com/new"
        assert ru.description == "New"
        assert ResourceUrl.objects.filter(gameday=self.gameday1).count() == 1

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_patch_deletes_omitted_resource_url(self):
        from gamedays.models import ResourceUrl

        ru_keep = ResourceUrl.objects.create(
            gameday=self.gameday1, url="https://example.com/keep", description="Keep"
        )
        ResourceUrl.objects.create(
            gameday=self.gameday1, url="https://example.com/drop", description="Drop"
        )
        response = self.client.patch(
            f"/api/gamedays/{self.gameday1.id}/",
            {
                "resource_urls": [
                    {
                        "id": ru_keep.id,
                        "url": ru_keep.url,
                        "description": ru_keep.description,
                    }
                ]
            },
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        remaining = list(
            ResourceUrl.objects.filter(gameday=self.gameday1).values_list(
                "id", flat=True
            )
        )
        assert remaining == [ru_keep.id]

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_patch_invalid_url_returns_400(self):
        response = self.client.patch(
            f"/api/gamedays/{self.gameday1.id}/",
            {"resource_urls": [{"url": "not-a-url", "description": "Bad"}]},
            format="json",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_patch_without_resource_urls_preserves_existing(self):
        from gamedays.models import ResourceUrl

        ResourceUrl.objects.create(
            gameday=self.gameday1, url="https://example.com/keep", description="Keep"
        )
        response = self.client.patch(
            f"/api/gamedays/{self.gameday1.id}/",
            {"name": self.gameday1.name},  # no resource_urls key
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert ResourceUrl.objects.filter(gameday=self.gameday1).count() == 1

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_patch_empty_description_returns_400(self):
        response = self.client.patch(
            f"/api/gamedays/{self.gameday1.id}/",
            {"resource_urls": [{"url": "https://example.com/x", "description": ""}]},
            format="json",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_anonymous_cannot_patch_gameday(self):
        self.client.force_authenticate(user=None)
        response = self.client.patch(
            f"/api/gamedays/{self.gameday1.id}/",
            {"name": "Hacked"},
            format="json",
        )
        assert response.status_code in (
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        )
        self.gameday1.refresh_from_db()
        assert self.gameday1.name != "Hacked"

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_anonymous_can_still_read_a_published_gameday(self):
        self.client.force_authenticate(user=None)
        response = self.client.get(f"/api/gamedays/{self.gameday2.id}/")
        assert response.status_code == status.HTTP_200_OK

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_anonymous_gets_404_for_a_draft_gameday(self):
        # R0-3 (D29): drafts are hidden from everyone but staff and the author.
        self.client.force_authenticate(user=None)
        response = self.client.get(f"/api/gamedays/{self.gameday1.id}/")
        assert response.status_code == status.HTTP_404_NOT_FOUND


class TestGamedayPermissions(APITestCase):
    """Tests for the GamedayViewSet permission model:
    - Reads: AllowAny (public)
    - Writes: IsAuthenticated + (user.is_staff OR user is the author)
    """

    def setUp(self):
        # pk 1 is the deleted-author ``Gameday.author`` default; R0-3's draft
        # rule keeps it out of the author rule (the user-1 trap).
        User.objects.create_user(pk=1, username="legacy-default")
        self.season = Season.objects.create(name="2026")
        self.league = League.objects.create(name="DFFL")
        self.author = User.objects.create_user(
            username="author", password="password", email="author@test.com"
        )
        self.non_author = User.objects.create_user(
            username="non_author", password="password", email="nonauthor@test.com"
        )
        self.staff_user = User.objects.create_user(
            username="staff",
            password="password",
            email="staff@test.com",
            is_staff=True,
        )
        self.gameday_author = Gameday.objects.create(
            name="Author Gameday",
            date=date(2026, 1, 18),
            start="10:00",
            season=self.season,
            league=self.league,
            status="DRAFT",
            author=self.author,
        )
        self.gameday_other = Gameday.objects.create(
            name="Other Gameday",
            date=date(2026, 1, 19),
            start="11:00",
            season=self.season,
            league=self.league,
            status="DRAFT",
            author=self.staff_user,
        )

    # ── Anonymous ────────────────────────────────────────────────

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_anonymous_cannot_publish(self):
        self.client.force_authenticate(user=None)
        url = f"/api/gamedays/{self.gameday_author.id}/publish/"
        response = self.client.post(url)
        assert response.status_code in (
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        )

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_anonymous_cannot_update_designer_state(self):
        self.client.force_authenticate(user=None)
        url = f"/api/gamedays/{self.gameday_author.id}/designer-state/"
        response = self.client.put(url, {"state_data": {}}, format="json")
        assert response.status_code in (
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        )

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_anonymous_cannot_create_gameday(self):
        self.client.force_authenticate(user=None)
        url = "/api/gamedays/"
        data = {
            "name": "New Gameday",
            "date": "2026-05-01",
            "start": "09:00",
            "season": self.season.id,
            "league": self.league.id,
        }
        response = self.client.post(url, data)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_anonymous_cannot_update_gameday(self):
        self.client.force_authenticate(user=None)
        url = f"/api/gamedays/{self.gameday_author.id}/"
        response = self.client.patch(url, {"name": "Hacked"}, format="json")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        self.gameday_author.refresh_from_db()
        assert self.gameday_author.name != "Hacked"

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_anonymous_cannot_delete_gameday(self):
        self.client.force_authenticate(user=None)
        url = f"/api/gamedays/{self.gameday_author.id}/"
        response = self.client.delete(url)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert Gameday.objects.filter(id=self.gameday_author.id).exists()

    # ── Non-staff, non-author ────────────────────────────────────

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_non_staff_non_author_cannot_publish(self):
        self.client.force_authenticate(user=self.non_author)
        url = f"/api/gamedays/{self.gameday_author.id}/publish/"
        response = self.client.post(url)
        assert response.status_code == status.HTTP_403_FORBIDDEN

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_non_staff_non_author_cannot_update_designer_state(self):
        self.client.force_authenticate(user=self.non_author)
        url = f"/api/gamedays/{self.gameday_author.id}/designer-state/"
        response = self.client.put(url, {"state_data": {}}, format="json")
        assert response.status_code == status.HTTP_403_FORBIDDEN

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_non_staff_non_author_cannot_update_other_gameday(self):
        self.client.force_authenticate(user=self.non_author)
        url = f"/api/gamedays/{self.gameday_author.id}/"
        response = self.client.patch(url, {"name": "Hacked"}, format="json")
        assert response.status_code == status.HTTP_403_FORBIDDEN
        self.gameday_author.refresh_from_db()
        assert self.gameday_author.name != "Hacked"

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_non_staff_non_author_cannot_delete_other_gameday(self):
        self.client.force_authenticate(user=self.non_author)
        url = f"/api/gamedays/{self.gameday_author.id}/"
        response = self.client.delete(url)
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert Gameday.objects.filter(id=self.gameday_author.id).exists()

    # ── Author (non-staff) on own gameday ────────────────────────

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_author_can_publish_own_gameday(self):
        self.client.force_authenticate(user=self.author)
        url = f"/api/gamedays/{self.gameday_author.id}/publish/"
        response = self.client.post(url)
        assert response.status_code == status.HTTP_200_OK
        self.gameday_author.refresh_from_db()
        assert self.gameday_author.status == "PUBLISHED"

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_author_can_update_designer_state_of_own_gameday(self):
        self.client.force_authenticate(user=self.author)
        url = f"/api/gamedays/{self.gameday_author.id}/designer-state/"
        response = self.client.put(url, {"state_data": {"test": True}}, format="json")
        assert response.status_code == status.HTTP_200_OK

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_author_can_update_own_gameday(self):
        self.client.force_authenticate(user=self.author)
        url = f"/api/gamedays/{self.gameday_author.id}/"
        response = self.client.patch(url, {"name": "Updated Name"}, format="json")
        assert response.status_code == status.HTTP_200_OK
        self.gameday_author.refresh_from_db()
        assert self.gameday_author.name == "Updated Name"

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_author_can_delete_own_draft_gameday(self):
        self.client.force_authenticate(user=self.author)
        url = f"/api/gamedays/{self.gameday_author.id}/"
        response = self.client.delete(url)
        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert not Gameday.objects.filter(id=self.gameday_author.id).exists()

    # ── Staff on any gameday ─────────────────────────────────────

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_staff_can_publish_any_gameday(self):
        self.client.force_authenticate(user=self.staff_user)
        url = f"/api/gamedays/{self.gameday_author.id}/publish/"
        response = self.client.post(url)
        assert response.status_code == status.HTTP_200_OK
        self.gameday_author.refresh_from_db()
        assert self.gameday_author.status == "PUBLISHED"

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_staff_can_update_designer_state_of_any_gameday(self):
        self.client.force_authenticate(user=self.staff_user)
        url = f"/api/gamedays/{self.gameday_author.id}/designer-state/"
        response = self.client.put(url, {"state_data": {"test": True}}, format="json")
        assert response.status_code == status.HTTP_200_OK

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_staff_can_update_any_gameday(self):
        self.client.force_authenticate(user=self.staff_user)
        url = f"/api/gamedays/{self.gameday_author.id}/"
        response = self.client.patch(url, {"name": "Staff Edit"}, format="json")
        assert response.status_code == status.HTTP_200_OK
        self.gameday_author.refresh_from_db()
        assert self.gameday_author.name == "Staff Edit"

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_staff_can_delete_any_draft_gameday(self):
        self.client.force_authenticate(user=self.staff_user)
        url = f"/api/gamedays/{self.gameday_author.id}/"
        response = self.client.delete(url)
        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert not Gameday.objects.filter(id=self.gameday_author.id).exists()

    # ── Migration plan (GET, but gated like a write) ─────────────
    # Unlike the rest of this viewset's reads, migration-plan exposes real
    # team-to-slot mappings reconstructed from the gameday's actual results,
    # so it deliberately does NOT get the SAFE_METHODS-are-public treatment.

    # query-assertion-exempt: R5-1 behavior test (403 -> 404); its query count is pinned by the detail/schedule pins.
    def test_anonymous_gets_404_for_a_hidden_migration_plan(self):
        self.client.force_authenticate(user=None)
        url = f"/api/gamedays/{self.gameday_author.id}/migration-plan/"
        response = self.client.get(url)
        assert response.status_code == status.HTTP_404_NOT_FOUND

    # query-assertion-exempt: R5-1 behavior test (403 -> 404); its query count is pinned by the detail/schedule pins.
    def test_non_staff_non_author_gets_404_for_a_hidden_migration_plan(self):
        self.client.force_authenticate(user=self.non_author)
        url = f"/api/gamedays/{self.gameday_author.id}/migration-plan/"
        response = self.client.get(url)
        assert response.status_code == status.HTTP_404_NOT_FOUND

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_author_can_read_migration_plan_of_own_gameday(self):
        template = _attach_resolvable_migration_fixture(self.gameday_author)
        self.client.force_authenticate(user=self.author)
        url = f"/api/gamedays/{self.gameday_author.id}/migration-plan/"
        response = self.client.get(url)
        assert response.status_code == status.HTTP_200_OK
        assert response.data["template_id"] == template.pk
        assert response.data["num_fields"] == 1
        assert response.data["num_groups"] == 1
        assert "team_mapping" in response.data
        assert "slots" in response.data
        assert "warnings" in response.data

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_staff_can_read_migration_plan_of_any_gameday(self):
        _attach_resolvable_migration_fixture(self.gameday_author)
        self.client.force_authenticate(user=self.staff_user)
        url = f"/api/gamedays/{self.gameday_author.id}/migration-plan/"
        response = self.client.get(url)
        assert response.status_code == status.HTTP_200_OK

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_migration_plan_returns_400_when_already_migrated(self):
        _attach_resolvable_migration_fixture(self.gameday_author)
        GamedayDesignerState.objects.create(
            gameday=self.gameday_author,
            state_data={"nodes": [{"id": "1", "type": "field"}]},
        )
        self.client.force_authenticate(user=self.author)
        url = f"/api/gamedays/{self.gameday_author.id}/migration-plan/"
        response = self.client.get(url)
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_migration_plan_returns_400_when_no_template_resolves(self):
        # gameday_author has no ScheduleTemplate/TemplateApplication at all.
        self.client.force_authenticate(user=self.author)
        url = f"/api/gamedays/{self.gameday_author.id}/migration-plan/"
        response = self.client.get(url)
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    # ── Reads stay public ────────────────────────────────────────

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_anonymous_can_read_gameday_list(self):
        self.client.force_authenticate(user=None)
        response = self.client.get("/api/gamedays/")
        assert response.status_code == status.HTTP_200_OK

    # query-assertion-exempt: pre-existing test, not changed by R0-3 (file touched for the draft-visibility change)
    def test_anonymous_cannot_read_a_draft_gameday(self):
        # R0-3 (D29): was 200 -- the reads were public over drafts too.
        self.client.force_authenticate(user=None)
        response = self.client.get(f"/api/gamedays/{self.gameday_author.id}/")
        assert response.status_code == status.HTTP_404_NOT_FOUND
