"""Gameday and result writes through ``gameday.edit`` / ``gameday.create`` (R3-2).

With ``gamedays`` *on* the kernel decides: the league admin of the gameday's
league, the gameday's author (D36) and a ``SYSTEM_ADMIN``, whose writes are
recorded as ``AuditEvent`` rows (D5). With every area *off* the legacy rule
(staff or author) decides and answers exactly as before.

Full requests run every middleware, whose reads differ by database; their
query budgets are asserted on the permission objects below (``TestBudget``).
"""

from http import HTTPStatus
from types import SimpleNamespace

from django.contrib.auth.models import AnonymousUser, User
from django.test import RequestFactory, TestCase
from django.urls import reverse
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient

from access.models import SYSTEM, AuditEvent, Grant
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON, Actor
from core.authz.adapters import check
from core.authz.drf import CanPermission
from core.authz.views import actor_for
from gamedays.models import Gameday, Gameinfo, Gameresult
from gamedays.permissions import (
    GamedayOwnerOrStaff,
    INLINE_REFUSAL,
    MayCreateGamedayLegacy,
    audited_write,
    gameday_of,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from gamedays.tests.test_shadow_choke_points import drf_request
from gamedays.views import GameinfoUpdateView, GamedayUpdateView


class WritesBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.la = cls.w.user_with("la", preset="LEAGUE_ADMIN", league=cls.w.a).user
        cls.sa = cls.w.user_with("sa", preset="SYSTEM_ADMIN").user
        cls.staff = User.objects.create_user("staff", is_staff=True)
        cls.plain = User.objects.create_user("plain")
        cls.author2 = User.objects.create_user("author2")
        cls.mine = cls.w.gameday(cls.w.a, Gameday.STATUS_DRAFT)
        Gameday.objects.filter(pk=cls.mine.pk).update(author=cls.author2)
        cls.draft_b = cls.w.gameday(cls.w.b, Gameday.STATUS_DRAFT)

    def setUp(self):
        pin_request_path_caches()

    def on(self):
        set_rollout(league="all", area="gamedays", mode=ON)

    def api(self, user=None):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user)
        return client

    def rename(self, user, gameday, name="renamed"):
        return self.api(user).patch(
            reverse("api-gameday-retrieve-update", kwargs={"pk": gameday.pk}),
            {"name": name},
            format="json",
        )

    def name_of(self, gameday):
        return Gameday.objects.get(pk=gameday.pk).name


class TestUpdateOn(WritesBase):
    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_the_league_admin_edits_their_leagues_gameday_only(self):
        self.on()
        assert self.rename(self.la, self.w.gd).status_code == HTTPStatus.OK
        assert self.name_of(self.w.gd) == "renamed"
        response = self.rename(self.la, self.w.gd_b, "other")
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert self.name_of(self.w.gd_b) == "gd"  # DB unchanged

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_the_author_edits_their_own_gameday_not_another_in_the_league(self):
        self.on()
        assert self.rename(self.author2, self.mine).status_code == HTTPStatus.OK
        response = self.rename(self.author2, self.w.gd, "other")
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert self.name_of(self.w.gd) == "gd"

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_staff_without_a_grant_is_refused_once_on(self):
        self.on()
        assert self.rename(self.staff, self.w.gd).status_code == HTTPStatus.FORBIDDEN

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_system_admin_write_records_an_audit_event(self):
        self.on()
        assert self.rename(self.sa, self.w.gd_b).status_code == HTTPStatus.OK
        row = AuditEvent.objects.get()
        assert (row.actor_id, row.action, row.scope_key, row.object_ref) == (
            self.sa.pk,
            "gameday.edit",
            f"league:{self.w.b.pk}",
            f"Gameday:{self.w.gd_b.pk}",
        )

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_league_admin_write_records_none(self):
        self.on()
        assert self.rename(self.la, self.w.gd).status_code == HTTPStatus.OK
        assert not AuditEvent.objects.exists()

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_reads_stay_public(self):
        self.on()
        url = reverse("api-gameday-retrieve-update", kwargs={"pk": self.w.gd.pk})
        assert self.api().get(url).status_code == HTTPStatus.OK


class TestLeagueMoves(WritesBase):
    def move(self, user, gameday, league):
        return self.api(user).patch(
            reverse("gameday-detail", kwargs={"pk": gameday.pk}),
            {"league": league.pk},
            format="json",
        )

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_league_admin_cannot_move_a_gameday_into_another_league(self):
        self.on()
        assert self.move(self.la, self.w.gd, self.w.b).status_code == 403
        assert Gameday.objects.get(pk=self.w.gd.pk).league_id == self.w.a.pk
        response = self.api(self.la).put(
            reverse("api-gameday-retrieve-update", kwargs={"pk": self.w.gd.pk}),
            {
                **self.api(self.la)
                .get(
                    reverse("api-gameday-retrieve-update", kwargs={"pk": self.w.gd.pk})
                )
                .data,
                "league": self.w.b.pk,
            },
            format="json",
        )
        assert response.status_code == 403
        assert Gameday.objects.get(pk=self.w.gd.pk).league_id == self.w.a.pk

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_off_a_move_stays_as_before(self):
        assert self.move(self.staff, self.w.gd, self.w.b).status_code == 200
        assert Gameday.objects.get(pk=self.w.gd.pk).league_id == self.w.b.pk

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_system_admin_move_is_recorded_in_both_leagues(self):
        self.on()
        assert self.move(self.sa, self.w.gd, self.w.b).status_code == 200
        keys = sorted(AuditEvent.objects.values_list("scope_key", flat=True))
        assert keys == sorted([f"league:{self.w.a.pk}", f"league:{self.w.b.pk}"])

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_the_page_refuses_a_move_into_another_league(self):
        self.on()
        self.client.force_login(self.la)
        url = reverse("league-gameday-update", kwargs={"pk": self.w.gd.pk})
        data = {
            "name": "moved",
            "season": self.w.season.pk,
            "league": self.w.b.pk,
            "date": "2030-05-04",
            "start": "10:00",
            "address": "Field 1",
            "urls-TOTAL_FORMS": 0,
            "urls-INITIAL_FORMS": 0,
        }
        response = self.client.post(url, data)
        assert response.status_code == 403
        assert Gameday.objects.get(pk=self.w.gd.pk).league_id == self.w.a.pk

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_creating_in_another_league_is_refused(self):
        self.on()
        Grant.objects.grant(
            self.author2, preset="LEAGUE_ADMIN", league=self.w.a, by=SYSTEM
        )
        payload = {
            "name": "new",
            "date": "2030-06-01",
            "start": "10:00",
            "season": self.w.season.pk,
        }
        client = self.api(self.author2)  # an author: the D15 gate lets them in
        response = client.post("/api/gamedays/", {**payload, "league": self.w.b.pk})
        assert response.status_code == 403
        assert not Gameday.objects.filter(name="new").exists()
        response = client.post("/api/gamedays/", {**payload, "league": self.w.a.pk})
        assert response.status_code == 201


class TestUpdatePage(WritesBase):
    def post_update(self, user, gameday, league):
        self.client.force_login(user)
        url = reverse("league-gameday-update", kwargs={"pk": gameday.pk})
        data = {
            "name": "edited",
            "season": self.w.season.pk,
            "league": league.pk,
            "date": "2030-05-04",
            "start": "10:00",
            "address": "Field 1",
            "urls-TOTAL_FORMS": 0,
            "urls-INITIAL_FORMS": 0,
        }
        return self.client.post(url, data)

    def scopes(self):
        return sorted(AuditEvent.objects.values_list("scope_key", flat=True))

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_move_into_an_on_league_is_recorded_there(self):
        set_rollout(league=self.w.b, area="gamedays", mode=ON)  # A stays off
        self.sa.is_staff = True  # A is off: the page's legacy rule lets staff in
        self.sa.save()
        assert self.post_update(self.sa, self.w.gd, self.w.b).status_code == 302
        assert Gameday.objects.get(pk=self.w.gd.pk).league_id == self.w.b.pk
        assert self.scopes() == [f"league:{self.w.b.pk}"]

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_move_out_of_an_on_league_is_recorded_there(self):
        set_rollout(league=self.w.a, area="gamedays", mode=ON)  # B stays off
        assert self.post_update(self.sa, self.w.gd, self.w.b).status_code == 302
        assert self.scopes() == [f"league:{self.w.a.pk}"]

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_move_between_on_leagues_is_recorded_once_in_each(self):
        self.on()
        assert self.post_update(self.sa, self.w.gd, self.w.b).status_code == 302
        assert self.scopes() == sorted(
            [f"league:{self.w.a.pk}", f"league:{self.w.b.pk}"]
        )

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_an_edit_keeps_the_author(self):
        assert self.post_update(self.staff, self.w.gd, self.w.a).status_code == 302
        gameday = Gameday.objects.get(pk=self.w.gd.pk)
        assert (gameday.name, gameday.author) == ("edited", self.w.author)
        self.on()
        assert self.post_update(self.la, self.w.gd, self.w.a).status_code == 302
        assert Gameday.objects.get(pk=self.w.gd.pk).author == self.w.author


class TestCreatePage(WritesBase):
    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_the_create_page_needs_gameday_create_in_the_target_league(self):
        self.on()
        self.client.force_login(self.staff)  # passes the page (no league yet)
        data = {
            "name": "paged",
            "season": self.w.season.pk,
            "league": self.w.a.pk,
            "date": "2030-05-04",
            "start": "10:00",
            "address": "Field 1",
            "urls-TOTAL_FORMS": 0,
            "urls-INITIAL_FORMS": 0,
        }
        url = reverse("league-gameday-create")
        assert self.client.post(url, data).status_code == 403
        assert not Gameday.objects.filter(name="paged").exists()


class TestUpdateOff(WritesBase):
    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_off_keeps_staff_or_author_and_its_refusal(self):
        assert self.rename(self.staff, self.w.gd).status_code == HTTPStatus.OK
        assert self.rename(self.author2, self.mine).status_code == HTTPStatus.OK
        response = self.rename(self.la, self.w.gd, "other")
        assert response.status_code == HTTPStatus.FORBIDDEN
        # DRF's default refusal, not the kernel's shared detail
        assert response.data["detail"] == PermissionDenied.default_detail
        assert not AuditEvent.objects.exists()

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_anonymous_writes_stay_refused(self):
        response = self.rename(None, self.w.gd)
        assert response.status_code in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN)


class TestViewSetWrites(WritesBase):
    def publish(self, user, gameday):
        return self.api(user).post(
            reverse("gameday-publish", kwargs={"pk": gameday.pk})
        )

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_publish_follows_the_gamedays_league(self):
        self.on()
        response = self.publish(self.la, self.draft_b)
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert Gameday.objects.get(pk=self.draft_b.pk).status == Gameday.STATUS_DRAFT
        assert self.publish(self.la, self.w.draft).status_code == HTTPStatus.OK

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_the_legacy_publish_endpoint_and_its_inline_refusal(self):
        url = reverse("api-gameday-publish", kwargs={"pk": self.w.draft.pk})
        response = self.api(self.la).post(url)
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.data["detail"] == INLINE_REFUSAL  # off: as before
        self.on()
        assert self.api(self.la).post(url).status_code == HTTPStatus.OK

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_viewset_patch_and_designer_state_follow_the_gamedays_league(self):
        self.on()
        url = reverse("gameday-detail", kwargs={"pk": self.draft_b.pk})
        response = self.api(self.la).patch(url, {"name": "x"}, format="json")
        assert response.status_code == HTTPStatus.FORBIDDEN
        state = reverse("gameday-designer-state", kwargs={"pk": self.draft_b.pk})
        response = self.api(self.la).put(state, {"state_data": {}}, format="json")
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert self.name_of(self.draft_b) == "gd"

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_system_admin_publish_and_result_are_recorded(self):
        self.on()
        assert self.publish(self.sa, self.draft_b).status_code == HTTPStatus.OK
        url = reverse("api-game-result", kwargs={"pk": self.w.g_b.pk})
        payload = {"halftime_score": {"home": 1, "away": 0}}
        assert self.api(self.sa).patch(url, payload, format="json").status_code == 200
        refs = sorted(AuditEvent.objects.values_list("object_ref", flat=True))
        assert refs == sorted(
            [f"Gameday:{self.draft_b.pk}", f"Gameday:{self.w.gd_b.pk}"]
        )

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_delete_and_designer_state(self):
        self.on()
        url = reverse("gameday-detail", kwargs={"pk": self.draft_b.pk})
        assert self.api(self.la).delete(url).status_code == HTTPStatus.FORBIDDEN
        assert Gameday.objects.filter(pk=self.draft_b.pk).exists()
        state = reverse("gameday-designer-state", kwargs={"pk": self.w.draft.pk})
        response = self.api(self.la).put(state, {"state_data": {}}, format="json")
        assert response.status_code == HTTPStatus.OK
        url = reverse("gameday-detail", kwargs={"pk": self.w.draft.pk})
        assert self.api(self.sa).delete(url).status_code == HTTPStatus.NO_CONTENT
        row = AuditEvent.objects.get()
        assert row.object_ref == f"Gameday:{self.w.draft.pk}"  # the pk before delete

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_auto_assign_follows_the_gamedays_league(self):
        self.on()
        url = reverse(
            "api-gameday-auto-assign-officials", kwargs={"pk": self.draft_b.pk}
        )
        assert self.api(self.la).post(url).status_code == HTTPStatus.FORBIDDEN
        url = reverse(
            "api-gameday-auto-assign-officials", kwargs={"pk": self.w.draft.pk}
        )
        assert self.api(self.la).post(url).status_code != HTTPStatus.FORBIDDEN

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_create_by_a_system_admin_in_a_league_that_is_on_is_recorded(self):
        self.on()
        self.sa.is_staff = True  # create has no league yet: the D15 rule decides
        self.sa.save()
        response = self.api(self.sa).post(
            "/api/gamedays/",
            {
                "name": "new",
                "date": "2030-06-01",
                "start": "10:00",
                "season": self.w.season.pk,
                "league": self.w.a.pk,
            },
            format="json",
        )
        assert response.status_code == HTTPStatus.CREATED
        row = AuditEvent.objects.get()
        assert row.action == "gameday.create"
        assert row.object_ref == f"Gameday:{response.data['id']}"


class TestMigrationPlan(WritesBase):
    def plan(self, user, gameday):
        return self.api(user).get(
            reverse("gameday-migration-plan", kwargs={"pk": gameday.pk})
        )

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_league_admin_without_is_staff_runs_it_once_on(self):
        assert self.plan(self.la, self.w.gd).status_code == HTTPStatus.FORBIDDEN
        self.on()
        assert self.plan(self.la, self.w.gd).status_code != HTTPStatus.FORBIDDEN
        assert self.plan(self.la, self.w.gd_b).status_code == HTTPStatus.FORBIDDEN

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_the_anonymous_keeps_its_403(self):
        assert self.plan(None, self.w.gd).status_code == HTTPStatus.FORBIDDEN
        self.on()
        assert self.plan(None, self.w.gd).status_code == HTTPStatus.FORBIDDEN


class TestResults(WritesBase):
    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_result_edits_follow_the_games_gameday(self):
        self.on()
        url = reverse("api-game-result", kwargs={"pk": self.w.g_b.pk})
        payload = {"halftime_score": {"home": 1, "away": 0}}
        response = self.api(self.la).patch(url, payload, format="json")
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.data["detail"] == INLINE_REFUSAL
        url = reverse("api-game-result", kwargs={"pk": self.w.g1.pk})
        response = self.api(self.la).patch(url, payload, format="json")
        assert response.status_code != HTTPStatus.FORBIDDEN

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_results_post_follows_the_games_gameday(self):
        self.on()
        game = self.w.g_b
        url = reverse(
            "api-gameday-game-results",
            kwargs={"gameday_pk": game.gameday_id, "game_pk": game.pk},
        )
        before = list(Gameresult.objects.filter(gameinfo=game).values())
        response = self.api(self.la).post(url, {}, format="json")
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert list(Gameresult.objects.filter(gameinfo=game).values()) == before
        game = self.w.g1
        url = reverse(
            "api-gameday-game-results",
            kwargs={"gameday_pk": game.gameday_id, "game_pk": game.pk},
        )
        response = self.api(self.la).post(url, {}, format="json")
        assert response.status_code != HTTPStatus.FORBIDDEN


class TestStaffPages(WritesBase):
    def page(self, user, name, gameday):
        self.client.force_login(user)
        return self.client.get(reverse(name, kwargs={"pk": gameday.pk}))

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_off_the_pages_stay_staff_only(self):
        assert (
            self.page(self.staff, "league-gameday-update", self.w.gd).status_code == 200
        )
        assert self.page(self.la, "league-gameday-update", self.w.gd).status_code == 403
        self.client.logout()
        response = self.client.get(
            reverse("league-gameday-update", kwargs={"pk": self.w.gd.pk})
        )
        assert response.status_code == HTTPStatus.FOUND  # to the login

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_on_the_league_admin_opens_their_leagues_pages(self):
        self.on()
        assert self.page(self.la, "league-gameday-update", self.w.gd).status_code == 200
        assert (
            self.page(self.la, "league-gameday-update", self.w.gd_b).status_code == 403
        )
        assert (
            self.page(self.plain, "league-gameday-update", self.w.gd).status_code == 403
        )

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_a_system_admin_delete_is_recorded(self):
        self.on()
        self.client.force_login(self.sa)
        url = reverse("league-gameday-delete", kwargs={"pk": self.draft_b.pk})
        assert self.client.post(url).status_code == HTTPStatus.FOUND
        assert not Gameday.objects.filter(pk=self.draft_b.pk).exists()
        row = AuditEvent.objects.get()
        assert row.object_ref == f"Gameday:{self.draft_b.pk}"
        assert row.scope_key == f"league:{self.w.b.pk}"

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_the_author_deletes_a_draft_but_not_a_published_gameday(self):
        self.on()
        self.client.force_login(self.w.author)
        published = reverse("league-gameday-delete", kwargs={"pk": self.w.gd.pk})
        assert self.client.post(published).status_code == HTTPStatus.FORBIDDEN
        assert Gameday.objects.filter(pk=self.w.gd.pk).exists()
        draft = reverse("league-gameday-delete", kwargs={"pk": self.w.draft.pk})
        assert self.client.post(draft).status_code == HTTPStatus.FOUND
        assert not Gameday.objects.filter(pk=self.w.draft.pk).exists()

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_the_league_admin_deletes_a_published_gameday(self):
        self.on()
        self.client.force_login(self.la)
        url = reverse("league-gameday-delete", kwargs={"pk": self.w.gd.pk})
        assert self.client.post(url).status_code == HTTPStatus.FOUND
        assert not Gameday.objects.filter(pk=self.w.gd.pk).exists()

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_off_staff_still_delete_a_published_gameday(self):
        self.client.force_login(self.staff)
        url = reverse("league-gameday-delete", kwargs={"pk": self.w.gd.pk})
        assert self.client.post(url).status_code == HTTPStatus.FOUND
        assert not Gameday.objects.filter(pk=self.w.gd.pk).exists()

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_the_schedule_delete_is_refused_in_another_league(self):
        self.on()
        self.client.force_login(self.la)
        url = reverse("league-gameday-gameinfos-delete", kwargs={"pk": self.w.gd_b.pk})
        assert self.client.post(url).status_code == HTTPStatus.FORBIDDEN
        assert Gameinfo.objects.filter(gameday=self.w.gd_b).exists()

    # query-assertion-exempt: a full request whose middleware reads differ by database; the budget is in TestBudget
    def test_the_detail_page_shows_the_schedule_buttons_per_gameday_edit(self):
        url = reverse("league-gameday-detail", kwargs={"pk": self.w.gd.pk})
        self.client.force_login(self.la)
        assert self.client.get(url).context["can_edit_schedule"] is False
        self.on()
        with self.settings(AUTHZ_CONTEXT=True):
            session = self.client.session
            session["active_league"] = self.w.b.pk
            session.save()
            # another active league: the page refuses (D19), so does the button
            update = reverse("league-gameday-update", kwargs={"pk": self.w.gd.pk})
            assert self.client.get(update).status_code == HTTPStatus.FORBIDDEN
            assert self.client.get(url).context["can_edit_schedule"] is False
            del session["active_league"]
            session.save()
        assert self.client.get(url).context["can_edit_schedule"] is True
        self.client.force_login(self.w.author)
        assert self.client.get(url).context["can_edit_schedule"] is True
        self.client.logout()
        assert self.client.get(url).context["can_edit_schedule"] is False


class TestBudget(WritesBase):
    """The decision costs the cached rollout rows in *off*; rows and grants in *on*."""

    def test_the_legacy_rule_decides_nothing_through_the_switch(self):
        perm = GamedayOwnerOrStaff()
        with self.assertNumQueries(0):
            assert perm.has_object_permission(drf_request(self.staff), None, self.w.gd)
            assert perm.has_object_permission(drf_request(self.staff), None, self.w.g1)
            assert not perm.has_object_permission(
                drf_request(self.staff), None, object()
            )
            assert perm.has_permission(drf_request(self.plain, "get"), None)
            assert perm.has_object_permission(
                drf_request(self.plain, "get"), None, object()
            )
        assert gameday_of(self.w.g1) == self.w.gd

    def test_the_create_rule_needs_a_login(self):
        perm = MayCreateGamedayLegacy()
        with self.assertNumQueries(0):
            assert not perm.has_permission(drf_request(AnonymousUser()), None)
        with self.assertNumQueries(0):  # staff never ask for authored gamedays
            assert perm.has_permission(drf_request(self.staff), None)

    def test_off_an_audited_write_opens_no_transaction(self):
        request = drf_request(self.staff)
        with self.assertNumQueries(1):  # the rollout rows
            with audited_write(request, "gameday.edit", self.w.gd) as write:
                pass
        assert write.obj == self.w.gd

    def test_on_a_failed_write_records_nothing(self):
        self.on()
        request = drf_request(self.sa)
        # rows, grants, and the savepoint the rollback undoes: no row is left
        with self.assertNumQueries(5):
            with self.assertRaises(RuntimeError):
                with audited_write(request, "gameday.edit", self.w.gd):
                    raise RuntimeError("the write failed")
        assert not AuditEvent.objects.exists()


class TestScheduleForm(WritesBase):
    def test_an_unchanged_row_is_not_written(self):
        view = GameinfoUpdateView()
        request = RequestFactory().post("/")
        request.user = self.staff
        view.setup(request, pk=self.w.gd.pk)
        unchanged = SimpleNamespace(has_changed=lambda: False)
        with self.assertNumQueries(2):  # the gameday, the rollout rows
            response = view.form_valid([unchanged])
        assert response.status_code == HTTPStatus.FOUND


class TestActiveLeagueThroughTheAdapters(WritesBase):
    """The rollout mode follows the object's league in both adapters (R3-2).

    The adapters still hand the request's active league to ``decide()``; it
    must not send an *on* league's gameday back to the legacy rule.
    """

    def setUp(self):
        super().setUp()
        set_rollout(league=self.w.a, area="gamedays", mode=ON)

    def test_drf_another_active_league_does_not_bring_back_is_staff(self):
        perm = CanPermission(
            "gameday.edit", per_object=True, legacy=GamedayOwnerOrStaff
        )
        request = drf_request(self.staff)
        request._authz_drf_bound = (Actor(user=self.staff), self.w.b.pk)
        with self.assertNumQueries(2):  # rows, grants
            assert not perm.has_object_permission(request, None, self.w.gd)

    def test_drf_an_object_less_check_takes_the_active_league(self):
        perm = CanPermission("gameday.create", legacy=MayCreateGamedayLegacy)
        on, off = drf_request(self.staff), drf_request(self.staff)
        on._authz_drf_bound = (Actor(user=self.staff), self.w.a.pk)
        off._authz_drf_bound = (Actor(user=self.staff), self.w.b.pk)
        with self.assertNumQueries(2):  # rows, grants: the kernel refuses
            assert not perm.has_permission(on, None)
        with self.assertNumQueries(1):  # rows: B is off, staff may create
            assert perm.has_permission(off, None)

    def test_the_page_adapter_ignores_another_active_league(self):
        view = GamedayUpdateView()
        request = RequestFactory().get("/")
        request.user = self.staff
        request._authz_view_bound = (Actor(user=self.staff), self.w.b.pk)
        view.setup(request, pk=self.w.gd.pk)
        actor, league = actor_for(request)
        assert league == self.w.b.pk
        with self.assertNumQueries(3):  # rows, the gameday, grants
            allowed = check(
                actor, view.can_action, view.get_can_object(), league, view.legacy_check
            )
        assert allowed is False
