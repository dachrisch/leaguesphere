"""Characterization pins for gamedays.api.views.

BE3 moves the result-update body and the publish/designer-state/migration-plan
bodies into services and splits the module into gameday and result views. These
tests pin the behaviour and the query counts that split must not change.
"""

from http import HTTPStatus
from unittest.mock import patch

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient
from rest_framework.reverse import reverse

from gamedays.models import Gameday, Gameinfo, Gameresult
from gamedays.tests.setup_factories.db_setup import DBSetup
from league_manager.constants import MAINTENANCE_CONFIG_CACHE_KEY

Q_RESULT_HALFTIME = 23  # + the gameday row lock (#3423)
Q_RESULT_FINAL = 30  # + the gameday row lock (#3423)
Q_RESULT_NONE = 18
Q_RESULT_FORBIDDEN = 4
Q_PUBLISH = 8
Q_PUBLISH_RESULTS = 3
Q_DESIGNER_GET = 7
Q_DESIGNER_PUT = 2


@pytest.fixture(autouse=True)
def _pin_caches():
    cache.set(MAINTENANCE_CONFIG_CACHE_KEY, {"scope": "off", "patterns": []}, 3600)
    cache.set("db_connection_status", True, 3600)


@pytest.fixture
def gameday(db):
    # These characterisations start from a draft (publish, unlock, results).
    gameday = DBSetup().g62_status_empty()
    Gameday.objects.filter(pk=gameday.pk).update(status=Gameday.STATUS_DRAFT)
    gameday.refresh_from_db()
    return gameday


@pytest.fixture
def staff(db):
    return DBSetup().create_new_user("char-staff", is_staff=True)


@pytest.fixture
def client(staff):
    api = APIClient()
    api.force_authenticate(user=staff)
    return api


def _first_game(gameday):
    return Gameinfo.objects.filter(gameday=gameday).order_by("pk").first()


def _result_url(game):
    return reverse("api-game-result", kwargs={"pk": game.pk})


@pytest.mark.django_db
class TestGameResultUpdateCharacterization:
    def test_halftime_sets_status_and_query_count(
        self, client, gameday, django_assert_num_queries
    ):
        game = _first_game(gameday)
        gameday.status = Gameday.STATUS_PUBLISHED
        gameday.save()

        with django_assert_num_queries(Q_RESULT_HALFTIME):
            response = client.patch(
                _result_url(game),
                {"halftime_score": {"home": 14, "away": 6}},
                format="json",
            )

        assert response.status_code == HTTPStatus.OK
        game.refresh_from_db()
        gameday.refresh_from_db()
        assert game.status == Gameinfo.STATUS_IN_PROGRESS
        assert gameday.status == Gameday.STATUS_IN_PROGRESS

    def test_final_completes_the_game(self, client, gameday, django_assert_num_queries):
        game = _first_game(gameday)
        gameday.status = Gameday.STATUS_PUBLISHED
        gameday.save()

        with django_assert_num_queries(Q_RESULT_FINAL):
            response = client.patch(
                _result_url(game),
                {"final_score": {"home": 28, "away": 12}},
                format="json",
            )

        assert response.status_code == HTTPStatus.OK
        game.refresh_from_db()
        assert game.status == Gameinfo.STATUS_COMPLETED
        assert response.data["final_score"] == {"home": 28, "away": 12}

    def test_patch_without_scores_is_a_noop(
        self, client, gameday, django_assert_num_queries
    ):
        game = _first_game(gameday)
        status_before = game.status

        with django_assert_num_queries(Q_RESULT_NONE):
            response = client.patch(_result_url(game), {}, format="json")

        assert response.status_code == HTTPStatus.OK
        game.refresh_from_db()
        assert game.status == status_before

    def test_non_staff_non_author_is_forbidden(
        self, gameday, django_assert_num_queries
    ):
        game = _first_game(gameday)
        other = DBSetup().create_new_user("char-other")
        api = APIClient()
        api.force_authenticate(user=other)

        with django_assert_num_queries(Q_RESULT_FORBIDDEN):
            response = api.patch(
                _result_url(game),
                {"final_score": {"home": 1, "away": 0}},
                format="json",
            )

        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.data["detail"] == (
            "You do not have permission to perform this action."
        )

    def test_negative_score_is_a_400(self, client, gameday, django_assert_num_queries):
        game = _first_game(gameday)

        with django_assert_num_queries(10):
            response = client.patch(
                _result_url(game),
                {"final_score": {"home": -1, "away": 0}},
                format="json",
            )

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert response.data["detail"] == (
            "Ergebnis kann nicht gespeichert werden: Der Punktestand jedes Teams "
            "muss eine nicht-negative Zahl sein."
        )

    def test_final_below_first_half_is_a_400(
        self, client, gameday, django_assert_num_queries
    ):
        game = _first_game(gameday)
        Gameresult.objects.filter(gameinfo=game, isHome=True).update(fh=2, sh=0)

        with django_assert_num_queries(10):
            response = client.patch(
                _result_url(game),
                {"final_score": {"home": 1, "away": 0}},
                format="json",
            )

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert response.data["detail"] == (
            "Der Endstand darf nicht unter dem Halbzeitstand liegen."
        )

    def test_negative_result_rolls_back(
        self, client, gameday, django_assert_num_queries
    ):
        from gameevents.service.result import NegativeResult

        game = _first_game(gameday)
        Gameresult.objects.filter(gameinfo=game).update(fh=0, sh=0)

        with patch(
            "gamedays.api.views.record_result_correction",
            side_effect=NegativeResult("internal detail"),
        ):
            with django_assert_num_queries(21):
                response = client.patch(
                    _result_url(game),
                    {"final_score": {"home": 1, "away": 0}},
                    format="json",
                )

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert response.data["detail"] == (
            "Ergebnis kann nicht gespeichert werden: Der Punktestand jedes Teams "
            "muss eine nicht-negative Zahl sein."
        )
        game.refresh_from_db()
        assert game.status != Gameinfo.STATUS_COMPLETED

    def test_invalid_envelope_rolls_back(
        self, client, gameday, django_assert_num_queries
    ):
        from gameevents.service.projector import InvalidEnvelope

        game = _first_game(gameday)
        Gameresult.objects.filter(gameinfo=game).update(fh=0, sh=0)

        with patch(
            "gamedays.api.views.record_result_correction",
            side_effect=InvalidEnvelope("broken"),
        ):
            with django_assert_num_queries(21):
                response = client.patch(
                    _result_url(game),
                    {"final_score": {"home": 1, "away": 0}},
                    format="json",
                )

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert response.data["detail"] == (
            "Ergebnis kann nicht im Ereignis-Log dieses Spiels gespeichert werden. "
            "Bitte an eine Administration wenden."
        )


@pytest.mark.django_db
class TestPublishCharacterization:
    def test_viewset_publish_syncs_the_canvas(
        self, client, gameday, django_assert_num_queries
    ):
        Gameresult.objects.filter(gameinfo__gameday=gameday).update(
            fh=None, sh=None, pa=None
        )
        url = reverse("gameday-publish", kwargs={"pk": gameday.pk})
        with patch("gamedays.api.views.designer_hooks.publish_canvas") as canvas:
            with django_assert_num_queries(Q_PUBLISH):
                response = client.post(url)

        assert response.status_code == HTTPStatus.OK
        gameday.refresh_from_db()
        assert gameday.status == Gameday.STATUS_PUBLISHED
        assert gameday.published_at is not None
        canvas.assert_called_once()

    def test_viewset_publish_twice_is_a_400(
        self, client, gameday, django_assert_num_queries
    ):
        gameday.status = Gameday.STATUS_PUBLISHED
        gameday.save()

        with django_assert_num_queries(2):
            response = client.post(
                reverse("gameday-publish", kwargs={"pk": gameday.pk})
            )

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert response.data["detail"] == (
            "Der Spieltag ist bereits veröffentlicht oder abgeschlossen."
        )

    def test_viewset_publish_with_results_is_a_409(
        self, client, gameday, django_assert_num_queries
    ):
        Gameresult.objects.filter(gameinfo__gameday=gameday).update(fh=1, sh=1)

        with django_assert_num_queries(Q_PUBLISH_RESULTS):
            response = client.post(
                reverse("gameday-publish", kwargs={"pk": gameday.pk})
            )

        assert response.status_code == HTTPStatus.CONFLICT
        assert "bereits Spielergebnisse eingetragen" in response.data["detail"]

    def test_viewset_publish_with_invalid_progression_lists_issues(
        self, client, gameday, django_assert_num_queries
    ):
        Gameresult.objects.filter(gameinfo__gameday=gameday).update(
            fh=None, sh=None, pa=None
        )

        class _Issue:
            code = "dangling"
            message = "kaputt"
            node_ids = ["n1"]

        with patch(
            "gamedays.api.views.designer_hooks.validate_canvas_progression",
            return_value=[_Issue()],
        ):
            with django_assert_num_queries(5):
                response = client.post(
                    reverse("gameday-publish", kwargs={"pk": gameday.pk})
                )

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert response.data["issues"] == [
            {"code": "dangling", "message": "kaputt", "node_ids": ["n1"]}
        ]

    def test_legacy_publish_endpoint_does_not_sync_the_canvas(
        self, client, gameday, django_assert_num_queries
    ):
        url = reverse("api-gameday-publish", kwargs={"pk": gameday.pk})
        with patch("gamedays.api.views.designer_hooks.publish_canvas") as canvas:
            with django_assert_num_queries(6):
                response = client.post(url)

        assert response.status_code == HTTPStatus.OK
        canvas.assert_not_called()


@pytest.mark.django_db
class TestDesignerStateCharacterization:
    def test_get_seeds_metadata_from_the_gameday(
        self, client, gameday, django_assert_num_queries
    ):
        with django_assert_num_queries(Q_DESIGNER_GET):
            response = client.get(
                reverse("gameday-designer-state", kwargs={"pk": gameday.pk})
            )

        assert response.status_code == HTTPStatus.OK
        metadata = response.data["state_data"]["metadata"]
        assert metadata["name"] == gameday.name
        assert metadata["status"] == gameday.status
        assert metadata["has_results"] is True

    def test_put_while_published_is_forbidden(
        self, client, gameday, django_assert_num_queries
    ):
        from gamedays.models import GamedayDesignerState

        gameday.status = Gameday.STATUS_PUBLISHED
        gameday.save()
        GamedayDesignerState.objects.create(
            gameday=gameday, state_data={"nodes": [{"id": "1", "type": "field"}]}
        )

        with django_assert_num_queries(Q_DESIGNER_PUT):
            response = client.put(
                reverse("gameday-designer-state", kwargs={"pk": gameday.pk}),
                {"state_data": {"nodes": []}},
                format="json",
            )

        assert response.status_code == HTTPStatus.FORBIDDEN
        assert "nur bearbeitet werden, solange der Spieltag im Entwurf ist" in (
            response.data["detail"]
        )


@pytest.mark.django_db
class TestMigrationPlanCharacterization:
    def test_anonymous_gets_404_for_a_hidden_draft(self, gameday):
        # R5-1: the object lookup hides the draft, so it 404s before the
        # migration plan's own 403.
        api = APIClient()

        response = api.get(reverse("gameday-migration-plan", kwargs={"pk": gameday.pk}))

        assert response.status_code == HTTPStatus.NOT_FOUND

    def test_already_migrated_is_a_400(
        self, client, gameday, django_assert_num_queries
    ):
        from gamedays.models import GamedayDesignerState

        GamedayDesignerState.objects.create(
            gameday=gameday, state_data={"nodes": [{"id": "1", "type": "field"}]}
        )

        # the gameday, and the rollout rows ``gameday.edit`` reads (R3-2)
        with django_assert_num_queries(2):
            response = client.get(
                reverse("gameday-migration-plan", kwargs={"pk": gameday.pk})
            )

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert "die Migration ist schon erfolgt" in response.data["detail"]


@pytest.mark.django_db
class TestQuerysetAndScheduleBranches:
    def test_unknown_search_key_is_ignored(
        self, client, gameday, django_assert_num_queries
    ):
        with django_assert_num_queries(4):
            response = client.get("/api/gamedays/?search=unknown:value")

        assert response.status_code == HTTPStatus.OK

    def test_status_search_filters(self, client, gameday, django_assert_num_queries):
        with django_assert_num_queries(4):
            response = client.get("/api/gamedays/?search=status:draft")

        assert response.status_code == HTTPStatus.OK

    def test_schedule_view_unknown_selector_returns_the_error_body(
        self, client, gameday, django_assert_num_queries
    ):
        with django_assert_num_queries(6):
            response = client.get(
                reverse("api-gameday-schedule", kwargs={"pk": gameday.pk}),
                {"get": "unknown"},
            )

        assert response.status_code == HTTPStatus.OK
        assert response.data["error"] == "Bitte Parameter 'get' verwenden"


@pytest.mark.django_db
class TestDebugListBranch:
    def test_debug_list_filters_by_debug_date(
        self, client, gameday, django_assert_num_queries
    ):
        from django.test import override_settings

        with override_settings(DEBUG=True, DEBUG_DATE=gameday.date):
            with django_assert_num_queries(4):
                response = client.get(reverse("api-gameday-list"))

        assert response.status_code == HTTPStatus.OK


@pytest.mark.django_db
class TestGameResultListUpdateBranches:
    def test_game_officials_update_rejects_an_invalid_item(
        self, client, gameday, django_assert_num_queries
    ):
        game = _first_game(gameday)

        with django_assert_num_queries(6):
            response = client.put(
                reverse("api-game-officials", kwargs={"pk": game.pk}),
                [{"position": "Referee", "name": "x" * 101}],
                format="json",
            )

        assert response.status_code == HTTPStatus.BAD_REQUEST

    def test_results_update_forbidden_for_a_stranger(
        self, gameday, django_assert_num_queries
    ):
        game = _first_game(gameday)
        other = DBSetup().create_new_user("char-stranger")
        api = APIClient()
        api.force_authenticate(user=other)

        with django_assert_num_queries(4):
            response = api.post(
                reverse(
                    "api-gameday-game-results",
                    kwargs={"gameday_pk": gameday.pk, "game_pk": game.pk},
                ),
                {"results": []},
                format="json",
            )

        assert response.status_code == HTTPStatus.FORBIDDEN

    def test_results_update_rejects_an_invalid_payload(
        self, client, gameday, django_assert_num_queries
    ):
        game = _first_game(gameday)

        with django_assert_num_queries(3):
            response = client.post(
                reverse(
                    "api-gameday-game-results",
                    kwargs={"gameday_pk": gameday.pk, "game_pk": game.pk},
                ),
                {"results": "nope"},
                format="json",
            )

        assert response.status_code == HTTPStatus.BAD_REQUEST
