"""F5.1: the gameday notice, its staff control and the ETag freshness."""

from unittest import mock

from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from gamedays.forms import GamedayNoticeForm
from gamedays.models import Gameday, GamedayNotice
from gamedays.service.gameday_notice import save_notice
from gamedays.tests.setup_factories.factories import GamedayFactory, UserFactory
from gamedays.views import GamedayUpdateView


class TestGamedayNoticeForm(SimpleTestCase):
    def test_a_cancel_without_text_gets_a_default(self):
        form = GamedayNoticeForm(data={"kind": "cancel", "message": " "})

        assert form.is_valid()
        assert form.cleaned_data["message"] == "Spieltag abgesagt"

    def test_an_info_without_text_is_a_clear(self):
        form = GamedayNoticeForm(data={"kind": "info", "message": "  "})

        assert form.is_valid()
        assert form.cleaned_data["message"] == ""

    def test_clear_wins_over_the_cancel_default(self):
        form = GamedayNoticeForm(data={"kind": "cancel", "message": "", "clear": "on"})

        assert form.is_valid()
        assert form.cleaned_data["message"] == ""

    def test_clear_ignores_the_typed_message(self):
        form = GamedayNoticeForm(
            data={"kind": "cancel", "message": "Noch da", "clear": "on"}
        )

        assert form.is_valid()
        assert form.cleaned_data["message"] == ""

    def test_a_message_longer_than_280_is_rejected(self):
        form = GamedayNoticeForm(data={"kind": "info", "message": "x" * 281})

        assert not form.is_valid()
        assert "message" in form.errors

    def test_a_plain_info_is_valid(self):
        form = GamedayNoticeForm(
            data={"kind": "info", "message": "  Feld 2 gesperrt  "}
        )

        assert form.is_valid()
        assert form.cleaned_data["message"] == "Feld 2 gesperrt"


class TestGamedayNoticeModel(TestCase):
    def test_one_notice_per_gameday(self):
        gameday = GamedayFactory()

        with self.assertNumQueries(1):
            GamedayNotice.objects.create(
                gameday=gameday, kind=GamedayNotice.KIND_INFO, message="Hinweis"
            )

        with self.assertRaises(IntegrityError):
            with self.assertNumQueries(2):
                with transaction.atomic():
                    GamedayNotice.objects.create(gameday=gameday, message="Zweiter")

    def test_str_names_the_gameday_and_kind_only_shortly(self):
        gameday = GamedayFactory()

        with self.assertNumQueries(1):
            notice = GamedayNotice.objects.create(
                gameday=gameday, kind=GamedayNotice.KIND_CANCEL, message="x" * 100
            )

        assert str(notice) == f"{gameday.pk}: cancel " + "x" * 40


@override_settings(LIVETICKER_PUSH_ENABLED=True)
class TestSaveNotice(TestCase):
    """The counts include the connected push receiver, so push is on."""

    def test_it_sets_the_notice_and_bumps_the_gameday(self):
        gameday = GamedayFactory()
        before = Gameday.objects.get(pk=gameday.pk).updated_at
        user = UserFactory()

        with self.assertNumQueries(11):
            save_notice(
                gameday,
                kind=GamedayNotice.KIND_CANCEL,
                message="Abgesagt wegen Sturm",
                user=user,
            )

        notice = GamedayNotice.objects.get(gameday=gameday)
        assert notice.kind == GamedayNotice.KIND_CANCEL
        assert notice.message == "Abgesagt wegen Sturm"
        assert notice.updated_by == user
        assert Gameday.objects.get(pk=gameday.pk).updated_at > before

    def test_it_updates_an_existing_notice(self):
        gameday = GamedayFactory()
        save_notice(gameday, kind="info", message="Alt", user=None)

        with self.assertNumQueries(9):
            save_notice(gameday, kind="cancel", message="Neu", user=None)

        assert GamedayNotice.objects.get(gameday=gameday).message == "Neu"

    def test_it_clears_the_notice_and_bumps_the_gameday(self):
        gameday = GamedayFactory()
        save_notice(gameday, kind="info", message="Hinweis", user=None)
        before = Gameday.objects.get(pk=gameday.pk).updated_at

        with self.assertNumQueries(5):
            save_notice(gameday, kind="info", message="", user=None)

        assert not GamedayNotice.objects.filter(gameday=gameday).exists()
        assert Gameday.objects.get(pk=gameday.pk).updated_at > before

    def test_clear_removes_a_cancel_notice(self):
        gameday = GamedayFactory()
        save_notice(gameday, kind="cancel", message="Abgesagt", user=None)

        with self.assertNumQueries(5):
            save_notice(
                gameday, kind="cancel", message="Abgesagt", user=None, clear=True
            )

        assert not GamedayNotice.objects.filter(gameday=gameday).exists()

    def test_a_failed_bump_rolls_back_the_notice(self):
        gameday = GamedayFactory()

        with self.assertRaises(ValueError):
            with self.assertNumQueries(999999):
                with mock.patch.object(Gameday, "save", side_effect=ValueError("boom")):
                    save_notice(gameday, kind="info", message="Hinweis", user=None)

        assert not GamedayNotice.objects.exists()

    def test_clearing_without_a_notice_still_bumps(self):
        gameday = GamedayFactory()
        before = Gameday.objects.get(pk=gameday.pk).updated_at

        with self.assertNumQueries(5):
            save_notice(gameday, kind="info", message="", user=None)

        assert Gameday.objects.get(pk=gameday.pk).updated_at > before

    @override_settings(LIVETICKER_PUSH_ENABLED=False)
    def test_a_disabled_push_skips_the_outbox_write(self):
        # The receiver returns before its gameday lookup and insert, so a
        # set costs two queries less than the enabled pin above; a clear
        # only loses the pending-row update.
        gameday = GamedayFactory()

        with self.assertNumQueries(9):
            save_notice(gameday, kind="info", message="Hinweis", user=None)
        with self.assertNumQueries(4):
            save_notice(gameday, kind="info", message="", user=None)


@override_settings(LIVETICKER_PUSH_ENABLED=True)
class TestStaffControl(TestCase):
    """The counts include the connected push receiver, so push is on."""

    @classmethod
    def setUpTestData(cls):
        cls.staff = UserFactory(username="notice-staff", is_staff=True)
        cls.gameday = GamedayFactory(status=Gameday.STATUS_PUBLISHED)

    def setUp(self):
        # Warm the middleware caches (maintenance config) so the counts below
        # do not depend on test order.
        self.client.get(
            reverse("league-gameday-detail", kwargs={"pk": self.gameday.pk})
        )

    def update_payload(self, **notice):
        data = {
            "name": "edited",
            "season": self.gameday.season_id,
            "league": self.gameday.league_id,
            "date": "2030-05-04",
            "start": "10:00",
            "address": "Field 1",
            "urls-TOTAL_FORMS": 0,
            "urls-INITIAL_FORMS": 0,
        }
        data.update(notice)
        return data

    def post_update(self, **notice):
        return self.client.post(
            reverse("league-gameday-update", kwargs={"pk": self.gameday.pk}),
            self.update_payload(**notice),
        )

    def test_staff_sets_the_notice(self):
        self.client.force_login(self.staff)

        with self.assertNumQueries(23):
            response = self.post_update(
                **{"notice-kind": "cancel", "notice-message": "Abgesagt wegen Sturm"}
            )

        assert response.status_code == 302
        notice = GamedayNotice.objects.get(gameday=self.gameday)
        assert notice.kind == GamedayNotice.KIND_CANCEL
        assert notice.message == "Abgesagt wegen Sturm"

    def test_staff_clears_the_notice(self):
        save_notice(self.gameday, kind="info", message="Alt", user=None)
        self.client.force_login(self.staff)

        with self.assertNumQueries(17):
            response = self.post_update(**{"notice-kind": "info", "notice-message": ""})

        assert response.status_code == 302
        assert not GamedayNotice.objects.filter(gameday=self.gameday).exists()

    def test_a_normal_edit_keeps_the_notice(self):
        save_notice(self.gameday, kind="info", message="Bleibt", user=None)
        self.client.force_login(self.staff)

        with self.assertNumQueries(11):
            response = self.post_update()

        assert response.status_code == 302
        assert GamedayNotice.objects.get(gameday=self.gameday).message == "Bleibt"

    def test_a_notice_message_without_kind_is_invalid(self):
        self.client.force_login(self.staff)

        with self.assertNumQueries(15):
            response = self.post_update(**{"notice-message": "Nur Text"})

        assert response.status_code == 200
        assert not GamedayNotice.objects.exists()

    def test_staff_clears_a_cancel_notice_with_the_explicit_control(self):
        save_notice(self.gameday, kind="cancel", message="Abgesagt", user=None)
        self.client.force_login(self.staff)
        # Warm this exact request path (the update page) so the pin measures
        # the POST alone, whatever suite ran before.
        self.client.get(
            reverse("league-gameday-update", kwargs={"pk": self.gameday.pk})
        )

        with self.assertNumQueries(17):
            response = self.post_update(
                **{
                    "notice-kind": "cancel",
                    "notice-message": "Abgesagt",
                    "notice-clear": "on",
                }
            )

        assert response.status_code == 302
        assert not GamedayNotice.objects.filter(gameday=self.gameday).exists()

    def test_a_non_staff_user_cannot_clear_it(self):
        save_notice(self.gameday, kind="info", message="Bleibt", user=None)
        self.client.force_login(UserFactory(username="plain-2", is_staff=False))

        with self.assertNumQueries(4):
            response = self.post_update(**{"notice-clear": "on"})

        assert response.status_code == 403
        assert GamedayNotice.objects.get(gameday=self.gameday).message == "Bleibt"

    def test_a_non_staff_user_cannot_set_it(self):
        self.client.force_login(UserFactory(username="plain", is_staff=False))

        with self.assertNumQueries(4):
            response = self.post_update(**{"notice-message": "Hack"})

        assert response.status_code == 403
        assert not GamedayNotice.objects.exists()

    def test_a_too_long_notice_is_refused_and_nothing_is_saved(self):
        self.client.force_login(self.staff)

        with self.assertNumQueries(15):
            response = self.post_update(**{"notice-message": "x" * 281})

        assert response.status_code == 200
        assert not GamedayNotice.objects.exists()


class TestNoticeEtagFreshness(APITestCase):
    """The gameday list ETag must change when the notice does (staff cached it)."""

    def setUp(self):
        self.user = User.objects.create_superuser(username="admin", password="pw")
        self.client.force_authenticate(user=self.user)
        self.gameday = GamedayFactory(status=Gameday.STATUS_PUBLISHED)

    def etag(self):
        response = self.client.get("/api/gamedays/")
        assert response.status_code == status.HTTP_200_OK
        return response["ETag"]

    def test_setting_a_notice_changes_the_list_etag(self):
        etag = self.etag()
        save_notice(self.gameday, kind="cancel", message="Abgesagt", user=self.user)

        with self.assertNumQueries(4):
            revalidated = self.client.get("/api/gamedays/", HTTP_IF_NONE_MATCH=etag)

        assert revalidated.status_code == status.HTTP_200_OK

    def test_clearing_a_notice_changes_the_list_etag(self):
        save_notice(self.gameday, kind="info", message="Hinweis", user=self.user)
        etag = self.etag()
        save_notice(self.gameday, kind="info", message="", user=self.user)

        with self.assertNumQueries(4):
            revalidated = self.client.get("/api/gamedays/", HTTP_IF_NONE_MATCH=etag)

        assert revalidated.status_code == status.HTTP_200_OK


class TestUpdatePageContext(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gameday = GamedayFactory()

    def context_for(self, request):
        view = GamedayUpdateView()
        view.setup(request)
        view.object = self.gameday
        return view.get_context_data()

    def test_a_post_context_binds_the_url_formset(self):
        # The POST branch of get_context_data is not reached through the view
        # flow (post always hands the formset over), so it is pinned here.
        with self.assertNumQueries(2):
            context = self.context_for(
                RequestFactory().post(f"/gameday/{self.gameday.pk}/update/")
            )

        assert context["url_formset"].is_bound
        assert context["notice_form"] is not None

    def test_a_get_context_leaves_the_formset_unbound(self):
        with self.assertNumQueries(2):
            context = self.context_for(
                RequestFactory().get(f"/gameday/{self.gameday.pk}/update/")
            )

        assert not context["url_formset"].is_bound
