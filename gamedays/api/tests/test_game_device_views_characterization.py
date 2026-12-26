"""Characterization of the device-lock/finalize/config seams before extraction.

Pins every branch of the helpers and views about to move into
``gamedays/api/game_device_views.py``. The view tests drive real stored
devices and real status transitions (never a patched helper returning its own
value), with exact query counts on every DB-touching path.
"""

import uuid
from http import HTTPStatus
from types import SimpleNamespace

from django.test import TestCase, override_settings
from django.utils import timezone
from gameevents.models import GameEvent
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from gamedays.api.game_device_views import (
    ConfigPenalties,
    ConfigRules,
    GameDeviceLockAPIView,
    GameFinalizeUpdateView,
    GameHalftimeAPIView,
    _client_id,
    _submission_already_applied,
)
from core.authz.drf import CanPermission
from gamedays.api.write_guards import (
    device_conflict,
    device_lock_response,
    finished_game_response,
    requested_device,
    validate_gamelog_payload,
)
from gamedays.models import GameLogSubmission, GameSetup
from gamedays.service.wrapper.gameinfo_wrapper import (
    STATUS_FIRST_HALF,
    STATUS_HALFTIME,
)
from gamedays.tests.setup_factories.factories import GameinfoFactory, UserFactory


class DeviceHelperCharacterization(TestCase):
    # query-assertion-exempt: pre-existing test, not changed by R2-5 (file touched for the rollout read's +1 query)
    def test_finished_game_response(self):
        conflict = finished_game_response(SimpleNamespace(status="beendet"))
        assert conflict.status_code == HTTPStatus.CONFLICT
        assert conflict.data["detail"] == "Dieses Spiel ist beendet."
        assert finished_game_response(SimpleNamespace(status="Geplant")) is None
        assert finished_game_response(SimpleNamespace()) is None

    # query-assertion-exempt: pre-existing test, not changed by R2-5 (file touched for the rollout read's +1 query)
    def test_device_conflict_and_requested_device(self):
        assert device_conflict("abc", "abc") is None
        assert device_conflict("abc", "") is None
        conflict = device_conflict("abc", "other")
        assert conflict.status_code == HTTPStatus.CONFLICT
        assert conflict.data["device_id"] == "abc"
        assert conflict.data["detail"] == "Dieses Spiel läuft auf einem anderen Gerät."
        request = APIRequestFactory().post("/", HTTP_X_SCORECARD_DEVICE="  phone-a  ")
        assert requested_device(request, {"device_id": "phone-b"}) == "phone-a"
        request = APIRequestFactory().post("/")
        assert requested_device(request, {"device_id": "phone-b"}) == "phone-b"
        assert requested_device(request, {}) == ""

    def test_device_lock_response_reads_the_stored_device_from_the_db(self):
        """A real stored device must short-circuit both views (no mock)."""
        game = GameinfoFactory()
        # the view's game.score check is the view tests' business: allow here
        view = SimpleNamespace(
            check_object_permissions=lambda request, obj: None,
            get_permissions=lambda: [CanPermission("game.score")],
        )
        request = Request(
            APIRequestFactory().post("/", HTTP_X_SCORECARD_DEVICE="other"),
            parser_context={"view": view},
        )
        assert device_lock_response(request, game.pk, {"device_id": "other"}) is None
        GameSetup.objects.create(gameinfo=game, device_id="stored-a")
        with self.assertNumQueries(1):
            conflict = device_lock_response(request, game.pk, {"device_id": "other"})
        assert conflict.status_code == HTTPStatus.CONFLICT
        assert conflict.data == {
            "detail": "Dieses Spiel läuft auf einem anderen Gerät.",
            "device_id": "stored-a",
        }

    # query-assertion-exempt: pre-existing test, not changed by R2-5 (file touched for the rollout read's +1 query)
    def test_client_id_accepts_none_uuid_and_rejects_junk(self):
        assert _client_id(None) is None
        assert _client_id("") is None
        identifier = uuid.uuid4()
        assert _client_id(f"  {identifier}  ") == identifier
        with self.assertRaises(ValidationError):
            _client_id("not-a-uuid")

    def test_submission_already_applied_checks_both_homes(self):
        game = GameinfoFactory()
        submitted = uuid.uuid4()
        other = uuid.uuid4()
        with self.assertNumQueries(2):
            assert _submission_already_applied(game, submitted) is False
        GameLogSubmission.objects.create(gameinfo=game, client_id=submitted)
        with self.assertNumQueries(1):
            assert _submission_already_applied(game, submitted) is True
        GameEvent.objects.create(
            game=game,
            seq=1,
            client_id=str(other),
            type="score",
            client_at=timezone.now(),
        )
        with self.assertNumQueries(2):
            assert _submission_already_applied(game, other) is True
        assert _submission_already_applied(game, None) is False

    # query-assertion-exempt: pre-existing test, not changed by R2-5 (file touched for the rollout read's +1 query)
    def test_gamelog_payload_validation(self):
        valid = {"event": [{"name": "touchdown"}], "half": 1}
        assert validate_gamelog_payload(valid) is None
        for payload in (
            {},
            {"event": "touchdown", "half": 1},
            {"event": [], "half": 1},
            {"event": ["touchdown"], "half": 1},
            {"event": [{}], "half": 1},
            {"event": [{"name": 3}], "half": 1},
            {"event": [{"name": "touchdown"}], "half": 3},
        ):
            with self.assertRaises(ValidationError):
                validate_gamelog_payload(payload)


class DeviceViewCharacterization(TestCase):
    def setUp(self):
        self.user = UserFactory(username="device_staff", is_staff=True)
        self.game = GameinfoFactory()
        self.factory = APIRequestFactory()

    def _request(self, method="put", user=None, device=None, drf=True):
        headers = {}
        if device:
            headers["HTTP_X_SCORECARD_DEVICE"] = device
        request = getattr(self.factory, method)("/", **headers)
        request.user = user or self.user
        if drf:
            request = Request(request)
            request.user = user or self.user
            # as after DRF's authentication: reading ``auth`` must not
            # authenticate again (that would reset the user to anonymous)
            request._auth = None
            request._authenticator = None
        return request

    @staticmethod
    def _run(view, handler, request, **kwargs):
        """Call a handler as DRF dispatch would: the request knows its view."""
        request.parser_context = {"view": view}
        return getattr(view, handler)(request, **kwargs)

    def test_halftime_rejects_illegal_transition(self):
        """A planned game cannot go to halftime: real status, real 409."""
        with self.assertNumQueries(3):
            response = self._run(
                GameHalftimeAPIView(), "put", self._request(), pk=self.game.pk
            )
        assert response.status_code == HTTPStatus.CONFLICT
        assert response.data["detail"] == "Dieser Spielstatus erlaubt keine Halbzeit."
        self.game.refresh_from_db()
        assert self.game.status != STATUS_HALFTIME

    def test_device_conflict_short_circuits_both_views(self):
        GameSetup.objects.create(gameinfo=self.game, device_id="stored-a")
        request = self._request(device="other")
        with self.assertNumQueries(3):
            halftime = self._run(GameHalftimeAPIView(), "put", request, pk=self.game.pk)
        assert halftime.status_code == HTTPStatus.CONFLICT
        assert halftime.data["device_id"] == "stored-a"
        with self.assertNumQueries(2):
            finalize = self._run(
                GameFinalizeUpdateView(), "update", request, pk=self.game.pk
            )
        assert finalize.status_code == HTTPStatus.CONFLICT
        assert finalize.data["device_id"] == "stored-a"

    @override_settings(LIVETICKER_PUSH_ENABLED=True)
    def test_halftime_and_finalize_apply_real_transitions(self):
        # Push is on so the final transition really writes its outbox row,
        # which the 25-query pin below counts.
        self.game.status = STATUS_FIRST_HALF
        self.game.save(update_fields=["status"])
        with self.assertNumQueries(8):
            response = self._run(
                GameHalftimeAPIView(), "put", self._request(), pk=self.game.pk
            )
        assert response.status_code == HTTPStatus.OK
        self.game.refresh_from_db()
        assert self.game.status == STATUS_HALFTIME
        # 22 = 18 + the F2.2 milestone work of the final transition (the
        # touchdown diff and the push outbox INSERT in its transaction);
        # + 3 for the gameday's status (lock, open games, update; #3423).
        with self.assertNumQueries(25):
            finalized = self._run(
                GameFinalizeUpdateView(), "update", self._request(), pk=self.game.pk
            )
        assert finalized.status_code == HTTPStatus.OK
        assert finalized.data
        assert GameSetup.objects.filter(gameinfo=self.game).count() == 1

    # query-assertion-exempt: pre-existing test, not changed by R2-5 (file touched for the rollout read's +1 query)
    def test_finalize_not_found_reports_404(self):
        with self.assertRaises(NotFound):
            self._run(GameFinalizeUpdateView(), "update", self._request(), pk=999999)

    # query-assertion-exempt: pre-existing test, not changed by R2-5 (file touched for the rollout read's +1 query)
    def test_finalize_reports_serializer_errors_without_a_write(self):
        self.game.status = STATUS_FIRST_HALF
        self.game.save(update_fields=["status"])
        request = self._request()
        request._full_data = {"hasFinalScoreChanged": [1, 2]}
        response = self._run(
            GameFinalizeUpdateView(), "update", request, pk=self.game.pk
        )
        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert "hasFinalScoreChanged" in response.data
        assert GameSetup.objects.get(gameinfo=self.game).homeCaptain == ""

    def test_device_lock_delete_permissions_and_not_found(self):
        view = GameDeviceLockAPIView()
        plain = UserFactory(username="device_plain", is_staff=False)
        with self.assertRaises(PermissionDenied) as refused:
            self._run(
                view, "delete", self._request("delete", user=plain), pk=self.game.pk
            )
        assert refused.exception.detail == (
            "Nur die Turnierleitung kann die Gerätesperre aufheben."
        )
        with self.assertRaises(NotFound):
            self._run(view, "delete", self._request("delete"), pk=999999)
        with self.assertRaises(NotFound):
            self._run(view, "delete", self._request("delete"), pk=self.game.pk)
        GameSetup.objects.create(gameinfo=self.game, device_id="stored-a")
        with self.assertNumQueries(4):  # + the rollout rows (R3-4)
            response = self._run(
                view, "delete", self._request("delete"), pk=self.game.pk
            )
        assert response.status_code == HTTPStatus.NO_CONTENT
        self.game.refresh_from_db()
        assert GameSetup.objects.get(gameinfo=self.game).device_id == ""

    def test_config_endpoints_return_non_empty_catalogue_and_rules(self):
        with self.assertNumQueries(0):
            response = ConfigPenalties().get(self._request("get"))
        assert response.status_code == HTTPStatus.OK
        assert response.data  # a handler returning [] must not pass
        with self.assertNumQueries(0):
            response = ConfigRules().get(self._request("get"))
        assert response.status_code == HTTPStatus.OK
        assert response.data
