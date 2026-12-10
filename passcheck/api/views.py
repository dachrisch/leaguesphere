import logging
from http import HTTPStatus

from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import permissions
from rest_framework.exceptions import PermissionDenied, NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema

from core.authz import decide
from gamedays.models import Gameday, Gameinfo
from gamedays.permissions import authz_actor
from gamedays.service.team_permission_decorators import get_user_request_permission
from gamedays.service.team_permission import UserRequestPermission
from passcheck.service.passcheck_service import (
    PasscheckService,
    PasscheckServicePlayers,
    PasscheckException,
)
from passcheck.service.request_api_service import RequestApiService

logger = logging.getLogger(__name__)


@extend_schema(responses=OpenApiTypes.OBJECT)
class PasscheckGamesAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @get_user_request_permission
    def get(self, request, *args, **kwargs):
        user_permission = kwargs.get("user_permission")
        gameday_id = kwargs.get("gameday")
        team_id = request.user.username
        passcheck = PasscheckService(user_permission=user_permission)
        try:
            return Response(
                passcheck.get_passcheck_games(team_id=team_id, gameday_id=gameday_id),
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
class PasscheckGamesStatusAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @get_user_request_permission
    def get(self, request, *args, **kwargs):
        user_permission = kwargs.get("user_permission")
        passcheck = PasscheckService(user_permission=user_permission)
        return Response(
            passcheck.get_passcheck_status(officials_team=request.user.username),
            status=HTTPStatus.OK,
        )


@extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
class PasscheckRosterAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @get_user_request_permission
    def get(self, request, **kwargs):
        team_id = kwargs.get("pk")
        gameday_id = kwargs.get("gameday")
        user_permission: UserRequestPermission = kwargs.get("user_permission")
        user_permission.is_user = True
        if team_id is None or gameday_id is None:
            raise ValidationError(detail=f"Team-ID and Gameday-ID is required!")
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
        """Interim gate (R0-5, D28; ``can()`` replaces it in R3-5).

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
        if not decide(
            authz_actor(request),
            "passcheck.run",
            gameday,
            legacy=lambda: self._may_write_roster(request.user, gameday),
        ):
            raise PermissionDenied(
                detail=f"Permission denied for Gameday: {gameday_id}"
            )
        passcheckservice = PasscheckServicePlayers()
        passcheckservice.create_roster_and_passcheck_verification(
            team_id, gameday_id, request.user, data
        )
        return Response(status=HTTPStatus.OK)
