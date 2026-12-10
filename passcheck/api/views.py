import logging
from http import HTTPStatus

from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import permissions
from rest_framework.exceptions import PermissionDenied, NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.settings import api_settings
from rest_framework.views import APIView

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema

from core.authz import decide
from core.authz.drf import CanPermission, bound
from gamedays.models import Gameday, Gameinfo
from passcheck.api.authz import (
    LEGACY_PERMISSION,
    lazy_game,
    lazy_gameday,
    lazy_team,
    require_user,
)
from gamedays.service.team_permission_decorators import get_user_request_permission
from gamedays.service.team_permission import UserRequestPermission
from passcheck.service.passcheck_service import (
    PasscheckService,
    PasscheckServicePlayers,
    PasscheckException,
)
from passcheck.service.request_api_service import RequestApiService

logger = logging.getLogger(__name__)


class _PasscheckAPIView(APIView):
    # The pass-check routes decide through the kernel (R3-5, D35).
    #
    # Authentication admits a Moodle-only referee too (an official actor, D16);
    # ``CanPermission`` with ``per_object`` refuses only the anonymous here, as
    # ``IsAuthenticated`` did, and the view decides on its games itself: one
    # ``decide()`` per game, with today's rule as the legacy answer. Wherever
    # today's rule answers, an official without a Django user gets today's 401.
    #

    authentication_classes = [*api_settings.DEFAULT_AUTHENTICATION_CLASSES]

    def get_permissions(self):
        return [
            CanPermission("passcheck.run", per_object=True, legacy=LEGACY_PERMISSION)
        ]

    def decide_game(self, request):
        """``(game, legacy) -> bool``: may the caller run the pass check on it?"""
        actor, league = bound(request)

        def gated(legacy):
            require_user(request)
            return legacy()

        return lambda game, legacy: decide(
            actor, "passcheck.run", game, league, legacy=lambda: gated(legacy)
        )


@extend_schema(responses=OpenApiTypes.OBJECT)
class PasscheckGamesAPIView(_PasscheckAPIView):
    @get_user_request_permission
    def get(self, request, *args, **kwargs):
        user_permission = kwargs.get("user_permission")
        gameday_id = kwargs.get("gameday")
        team_id = request.user.username
        passcheck = PasscheckService(user_permission=user_permission)
        try:
            return Response(
                passcheck.get_passcheck_games(
                    team_id=team_id,
                    gameday_id=gameday_id,
                    decide_game=self.decide_game(request),
                    legacy_gate=lambda: require_user(request),
                ),
                status=HTTPStatus.OK,
            )
        except PasscheckException:
            raise PermissionDenied(detail=f"Permission denied for {team_id}")


@extend_schema(responses=OpenApiTypes.OBJECT)
class PasscheckApprovalUrlAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, **kwargs):
        team_id = kwargs.get("team_id")
        try:
            return Response(
                RequestApiService.get_equipment_approval_url(team_id),
                status=HTTPStatus.OK,
            )
        except ValueError:
            raise NotFound(
                detail=f"Keine Equipment-Genehmigung gefunden für das Team: {team_id}"
            )
        except PermissionError:
            raise PermissionDenied(
                detail=f"Kein Zugriff auf die Equipment-Genehmigung. Bitte an Admin wenden (403)."
            )


@extend_schema(responses=OpenApiTypes.OBJECT)
class PasscheckGamesStatusAPIView(_PasscheckAPIView):
    @get_user_request_permission
    def get(self, request, *args, **kwargs):
        user_permission = kwargs.get("user_permission")
        passcheck = PasscheckService(user_permission=user_permission)
        return Response(
            passcheck.get_passcheck_status(
                officials_team=request.user.username,
                decide_game=self.decide_game(request),
                legacy_gate=lambda: require_user(request),
            ),
            status=HTTPStatus.OK,
        )


@extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
class PasscheckRosterAPIView(_PasscheckAPIView):
    # A team's roster on a gameday: read (GET) and write with the verification (PUT).
    #
    # GET is ``passcheck.read`` on the gameday's game (see ``passcheck.api.authz``)
    # or ``roster.read`` on the team itself (its team manager); today any login
    # reads it (the known gap of R0-5, Q27), and the date rule exempts staff.
    # With the area on the date rule exempts the league admin and the system
    # admin: the holders of ``roster.edit`` on the gameday. PUT is
    # ``passcheck.run`` on the game; today R0-5's gate (D28).
    #

    def get_permissions(self):
        if self.request.method == "GET":
            return [
                CanPermission(
                    "passcheck.read", per_object=True, legacy=LEGACY_PERMISSION
                )
            ]
        return super().get_permissions()

    @get_user_request_permission
    def get(self, request, **kwargs):
        team_id = kwargs.get("pk")
        gameday_id = kwargs.get("gameday")
        user_permission: UserRequestPermission = kwargs.get("user_permission")
        user_permission.is_user = True
        if team_id is None or gameday_id is None:
            raise ValidationError(detail=f"Team-ID and Gameday-ID is required!")
        actor, league = bound(request)

        def legacy():  # today: any login reads (R0-5's known gap)
            require_user(request)
            return True

        if not (
            decide(
                actor,
                "passcheck.read",
                lazy_game(actor, "passcheck.read", team_id, gameday_id),
                league,
                legacy=legacy,
            )
            or decide(actor, "roster.read", lazy_team(team_id), league, legacy=legacy)
        ):
            raise PermissionDenied(
                detail=f"Permission denied for Gameday: {gameday_id}"
            )
        # The date rule exempts ``is_staff``: today staff; with the area on the
        # league admin and the system admin, the holders of ``roster.edit`` on
        # the gameday (R3-5). The flag only feeds the date rule here: the
        # roster is unmasked for every reader of this route (``is_user``).
        user_permission.is_staff = decide(
            actor,
            "roster.edit",
            lazy_gameday(gameday_id),
            league,
            legacy=lambda: user_permission.is_staff,
        )
        passcheck = PasscheckService(user_permission)
        try:
            return Response(
                passcheck.get_roster_with_validation(int(team_id), int(gameday_id)),
                status=HTTPStatus.OK,
            )
        except PasscheckException:
            raise PermissionDenied(
                detail=f"Permission denied for Gameday: {gameday_id}"
            )
        except LookupError:
            # The cause stays in the server log; the response only names the
            # ids from the URL (CodeQL py/stack-trace-exposure).
            logger.exception(
                "Roster lookup failed for team %s on gameday %s",
                team_id,
                gameday_id,
            )
            raise NotFound(
                detail=f"Not found for Team: {team_id} on Gameday: {gameday_id}"
            )

    @staticmethod
    def _may_write_roster(user, gameday) -> bool:
        """Today's gate (R0-5, D28), the legacy answer of the PUT.

        Staff, the gameday's author, or an account whose own team plays or
        officiates on that gameday. The test is on the *caller's* team (the
        officiating account writes the opponent's roster), not on the
        roster's team.
        """
        if user.is_staff or gameday.author_id == user.pk:
            return True
        return (
            Gameinfo.objects.filter(gameday=gameday)
            .filter(
                Q(officials__name=user.username)
                | Q(gameresult__team__name=user.username)
            )
            .exists()
        )

    def put(self, request, **kwargs):
        data = request.data
        team_id = kwargs.get("pk")
        gameday_id = kwargs.get("gameday")
        gameday = get_object_or_404(Gameday, pk=gameday_id)
        actor, league = bound(request)

        def legacy():
            require_user(request)
            return self._may_write_roster(request.user, gameday)

        if not decide(
            actor,
            "passcheck.run",
            lazy_game(actor, "passcheck.run", team_id, gameday.pk),
            league,
            legacy=legacy,
        ):
            raise PermissionDenied(
                detail=f"Permission denied for Gameday: {gameday_id}"
            )
        user = request.user if actor.is_user else None
        passcheckservice = PasscheckServicePlayers()
        passcheckservice.create_roster_and_passcheck_verification(
            team_id,
            gameday_id,
            user,
            data,
            official_id=None if user is not None else actor.official_id,
        )
        return Response(status=HTTPStatus.OK)
