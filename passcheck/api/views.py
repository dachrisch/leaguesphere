import logging
from collections.abc import Mapping
from http import HTTPStatus

from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from rest_framework import permissions
from rest_framework.exceptions import PermissionDenied, NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.settings import api_settings
from rest_framework.views import APIView

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema

from core.authz import ON, SHADOW, can, decide, scopes_for, shadow_compare
from core.authz.drf import CanPermission, OfficialAuthentication, bound
from core.roster_port import BannedPlayerSelected
from gamedays.models import Gameday, Gameinfo, Team
from passcheck.models import PasscheckVerification
from gamedays.permissions import audited_write
from passcheck.api.authz import (
    LEGACY_PERMISSION,
    VISIBILITY_ACTION,
    lazy_game,
    lazy_gameday,
    lazy_team,
    require_user,
    visibility_mode,
)
from gamedays.service.team_permission_decorators import get_user_request_permission
from gamedays.service.team_permission import UserRequestPermission
from passcheck.service.passcheck_service import (
    PasscheckService,
    PasscheckServicePlayers,
    EligibilityNotConfigured,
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

    authentication_classes = [
        *api_settings.DEFAULT_AUTHENTICATION_CLASSES,
        OfficialAuthentication,
    ]

    def get_permissions(self):
        return [
            CanPermission("passcheck.run", per_object=True, legacy=LEGACY_PERMISSION)
        ]

    def decide_game(self, request):
        """``(game, legacy) -> bool``: may the caller run the pass check on it?"""
        actor, league = bound(request)
        # today's gate (a Django user) runs inside the legacy answer: the
        # service passes it as ``legacy_gate``
        return lambda game, legacy: decide(
            actor, "passcheck.run", game, league, legacy=legacy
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
            raise PermissionDenied(
                detail=_("passcheck.api.permission_denied_team") % {"team": team_id}
            )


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
                detail=_("passcheck.api.equipment_approval_not_found")
                % {"team_id": team_id}
            )
        except PermissionError:
            raise PermissionDenied(
                detail=_("passcheck.api.equipment_approval_forbidden")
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


MAX_OFFICIAL_NAME = PasscheckVerification._meta.get_field("official_name").max_length


def _is_roster_payload(data) -> bool:
    """A selection to write: ``roster`` lists ``{"id", "jersey_number"}``."""
    if not isinstance(data, Mapping) or not isinstance(data.get("roster"), list):
        return False
    return all(
        isinstance(entry, Mapping) and "id" in entry and "jersey_number" in entry
        for entry in data["roster"]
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
        if team_id is None or gameday_id is None:
            raise ValidationError(detail=_("passcheck.api.team_and_gameday_required"))
        actor, league = bound(request)
        # One decision: ``roster.read`` on the team for its own managers (and
        # anyone holding it there), else ``passcheck.read`` on the game. The
        # holders are told apart by their grants, so shadow compares the
        # action the kernel would use (R3-5, coordinator ruling 2).
        if int(team_id) in scopes_for(actor, "roster.read").team_ids:
            action, obj = "roster.read", lazy_team(team_id)
        else:
            action = "passcheck.read"
            obj = lazy_game(actor, action, team_id, gameday_id, league)
        asked = []

        def legacy():  # today: any login reads (R0-5's known gap)
            asked.append(True)
            require_user(request)
            return True

        # R5-2 closes R0-5's read gap under the ``visibility`` area (D12): *on*
        # the same object-bound kernel rule decides, so the officiating team's
        # TM/SCOREKEEPER (D35), the acting signed-up referee (D30) and the
        # league's LA still read while a login with no right does not. *off*
        # keeps R3-5's ``rosters`` decision and adds no query:
        # ``visibility_mode`` returns without resolving the object while no
        # ``visibility`` row is live.
        visibility = visibility_mode(actor, obj, league)
        if visibility == ON:
            allowed = can(actor, action, obj, league)
        else:
            allowed = decide(actor, action, obj, league, legacy=legacy)
            if visibility == SHADOW:
                # today (any login) versus the grant: the visibility area's
                # shadow evidence (R5-2, plan §2.1), counted under its area.
                shadow_compare(
                    actor,
                    VISIBILITY_ACTION,
                    obj,
                    league,
                    True,
                    can(actor, action, obj, league),
                )
        if not allowed:
            raise PermissionDenied(
                detail=_("passcheck.api.permission_denied_gameday")
                % {"gameday_id": gameday_id}
            )
        if not asked:
            # the kernel decided: the date rule exempts the holders of
            # ``roster.edit`` on the gameday (LA, SYSTEM_ADMIN) instead of
            # staff. Not a decision of its own: it only lifts the date rule.
            user_permission.is_staff = can(
                actor, "roster.edit", lazy_gameday(gameday_id), league
            )
        # only an admitted reader gets here: it reads the roster unmasked
        user_permission.is_user = True
        passcheck = PasscheckService(user_permission)
        try:
            return Response(
                passcheck.get_roster_with_validation(int(team_id), int(gameday_id)),
                status=HTTPStatus.OK,
            )
        except PasscheckException:
            raise PermissionDenied(
                detail=_("passcheck.api.permission_denied_gameday")
                % {"gameday_id": gameday_id}
            )
        except EligibilityNotConfigured as error:
            logger.warning("Passcheck of gameday %s refused: %s", gameday_id, error)
            return Response(
                {
                    "detail": _("passcheck.api.eligibility_not_configured")
                    % {"league": error.league_name}
                },
                status=HTTPStatus.CONFLICT,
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
                detail=_("passcheck.api.roster_not_found")
                % {"team_id": team_id, "gameday_id": gameday_id}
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
                | Q(officials__name_history__name=user.username)
                | Q(gameresult__team__name_history__name=user.username)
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

        game = lazy_game(actor, "passcheck.run", team_id, gameday.pk, league)
        if not decide(actor, "passcheck.run", game, league, legacy=legacy):
            raise PermissionDenied(
                detail=_("passcheck.api.permission_denied_gameday")
                % {"gameday_id": gameday_id}
            )
        if not _is_roster_payload(data):
            raise ValidationError(detail=_("passcheck.api.roster_payload_invalid"))
        if len(str(data.get("official_name") or "")) > MAX_OFFICIAL_NAME:
            raise ValidationError(
                {
                    "official_name": _("passcheck.api.official_name_too_long")
                    % {"max": MAX_OFFICIAL_NAME}
                }
            )
        user = request.user if actor.is_user else None
        # the roster, the verification and its audit row (D5) commit together
        with audited_write(request, "passcheck.run", game):
            try:
                PasscheckServicePlayers().create_roster_and_passcheck_verification(
                    team_id,
                    gameday_id,
                    user,
                    data,
                    official_id=None if user is not None else actor.official_id,
                )
            except Team.DoesNotExist:
                raise NotFound(
                    detail=_("passcheck.api.roster_not_found")
                    % {"team_id": team_id, "gameday_id": gameday_id}
                )
            except BannedPlayerSelected as error:
                # The ban is roster data: refuse the write with its message.
                # The exception text is internal and stays in the log; the
                # client detail is rebuilt from the structured entries
                # (CodeQL py/stack-trace-exposure).
                logger.warning("Selection on gameday %s refused: %s", gameday_id, error)
                raise ValidationError(
                    detail="; ".join(
                        f"{name}: {message}" for name, message in error.entries
                    )
                )
        return Response(status=HTTPStatus.OK)
