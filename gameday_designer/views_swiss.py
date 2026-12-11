"""Swiss tournament API views for the gameday designer."""

import logging

from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.authz.drf import CanPermission
from gamedays.models import Gameday
from gamedays.permissions import GamedayOwnerOrStaff, audited_write, legacy_message
from gameday_designer.permissions import SWISS_DETAIL
from gameday_designer.serializers import (
    SwissGenerateOverridesSerializer,
    SwissRoundTimesRequestSerializer,
    SwissSetupRequestSerializer,
)
from gameday_designer.service.swiss_tournament_service import (
    SwissTournamentError,
    SwissTournamentService,
)

logger = logging.getLogger(__name__)

# Fixed client-facing error details. The service's own message is internal
# detail that stays in the server log, so it cannot leak through the API
# (CodeQL py/stack-trace-exposure).
_SWISS_SETUP_ERROR = (
    "Swiss setup failed: check the team selection, rounds, fields and game " "duration."
)
_SWISS_GENERATE_ERROR = (
    "The next round could not be generated: check the Swiss setup and confirm "
    "that all games of the previous round are completed."
)
_SWISS_STANDINGS_ERROR = (
    "Standings are unavailable: this gameday has no Swiss tournament setup."
)
_SWISS_RESET_ERROR = "The Swiss tournament could not be reset."
_SWISS_ROUND_TIMES_ERROR = "The round times could not be updated."


def _flatten_errors(errors, default: str) -> str:
    """Flatten DRF serializer errors into one message.

    A nested serializer produces a dict of field errors; a plain field a list.
    """
    parts = []
    for field, field_errors in errors.items():
        if isinstance(field_errors, dict):
            details = "; ".join(
                f"{key}: {', '.join(str(err) for err in errs)}"
                for key, errs in field_errors.items()
            )
        else:
            details = "; ".join(str(err) for err in field_errors)
        parts.append(f"{field}: {details}")
    return "; ".join(parts) or default


def _get_swiss_write_gameday(view, request, gameday_id):
    """Fetch a gameday for a mutating Swiss endpoint, enforcing write access.

    A Swiss write is ``gameday.edit`` on the gameday (R3-8, the action R3-2
    uses); while the area is off the legacy rule decides: only the gameday's
    author or staff, as ``GamedayViewSet``'s write gating. APIView does not run
    object-level permissions, so the view asks for them here. Missing gamedays
    still surface as 404; unauthorized users get 403 (never 200).
    """
    # the author joined: the legacy rule compares it without another query
    gameday = get_object_or_404(Gameday.objects.select_related("author"), pk=gameday_id)
    view.check_object_permissions(request, gameday)
    return gameday


@extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
class SwissSetupView(APIView):
    """
    POST /api/designer/gamedays/<gameday_id>/swiss/setup/
    Body: {seed_team_ids: [int], rounds: int, fields: int,
           game_duration: int, round_start_overrides?: {round: "HH:MM"}}

    Persists the Swiss tournament config on the gameday's designer state.

    Returns:
        200: {success: true, config: {...}}
        400: {error: str}
    """

    permission_classes = [
        legacy_message(
            CanPermission(
                "gameday.edit",
                per_object=True,
                legacy=IsAuthenticated & GamedayOwnerOrStaff,
            ),
            SWISS_DETAIL,
        )
    ]

    def post(self, request, gameday_id):
        gameday = _get_swiss_write_gameday(self, request, gameday_id)
        if gameday.status != Gameday.STATUS_DRAFT:
            return Response(
                {"error": "Swiss setup is only available in draft status"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = SwissSetupRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        try:
            with audited_write(request, "gameday.edit", gameday):
                config = SwissTournamentService(gameday).setup(
                    **serializer.validated_data
                )
        except SwissTournamentError:
            logger.exception("Swiss setup failed for gameday %s", gameday.pk)
            return Response(
                {"error": _SWISS_SETUP_ERROR}, status=status.HTTP_400_BAD_REQUEST
            )
        return Response({"success": True, "config": config})


@extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
class SwissGenerateRoundView(APIView):
    """
    POST /api/designer/gamedays/<gameday_id>/swiss/generate-round/

    Resolves the next round via SwissRoundResolver and materializes it as
    Gameinfo/Gameresult rows plus designer Game nodes. Round 1 needs no
    prior results; later rounds require every game of the previous round to
    be completed, and generation stops after the configured round count.

    An optional full-manual override envelope replaces the resolver result:
    {pairings: [{home_team_id, away_team_id, field?, start_time?}],
     bye_team_id?}. It is validated (team coverage, field range, HH:MM)
    and any failure returns 400 {error}.

    Returns:
        200: {success: true, round: int, pairings: [...],
              bye_team_id: int | None, game_ids: [int]}
        400: {error: str}
    """

    permission_classes = [
        legacy_message(
            CanPermission(
                "gameday.edit",
                per_object=True,
                legacy=IsAuthenticated & GamedayOwnerOrStaff,
            ),
            SWISS_DETAIL,
        )
    ]

    def post(self, request, gameday_id):
        gameday = _get_swiss_write_gameday(self, request, gameday_id)
        try:
            if request.query_params.get("dry_run") == "true":
                preview = SwissTournamentService(gameday).preview_round()
                return Response({"success": True, **preview})
            overrides = None
            if request.data:
                serializer = SwissGenerateOverridesSerializer(data=request.data)
                if not serializer.is_valid():
                    return Response(
                        {
                            "error": _flatten_errors(
                                serializer.errors, "invalid overrides"
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                overrides = serializer.validated_data
            with audited_write(request, "gameday.edit", gameday):
                generated = SwissTournamentService(gameday).generate_round(
                    overrides=overrides
                )
        except SwissTournamentError:
            logger.exception("Swiss round generation failed for gameday %s", gameday.pk)
            return Response(
                {"error": _SWISS_GENERATE_ERROR}, status=status.HTTP_400_BAD_REQUEST
            )
        return Response({"success": True, **generated})


@extend_schema(responses=OpenApiTypes.OBJECT)
class SwissStandingsView(APIView):
    """
    GET /api/designer/gamedays/<gameday_id>/swiss/standings/

    Live table from completed Swiss games (win=2/draw=1) plus 2 pts per bye,
    ordered by points then seed. Read by the organizer's round control panel
    (the public liveticker view reuses the same query in slice 3).

    Returns:
        200: {standings: [...], rounds_completed: int, rounds_total: int}
        400: {error: str} (no Swiss setup on this gameday)
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, gameday_id):
        gameday = get_object_or_404(Gameday, pk=gameday_id)
        service = SwissTournamentService(gameday)
        try:
            standings = service.standings()
            config = service.get_config()
        except SwissTournamentError:
            logger.exception("Swiss standings failed for gameday %s", gameday.pk)
            return Response(
                {"error": _SWISS_STANDINGS_ERROR},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            {
                "standings": standings,
                "rounds_completed": len(config.get("completedRounds") or []),
                "rounds_total": config["rounds"],
            }
        )


@extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
class SwissResetView(APIView):
    """
    POST /api/designer/gamedays/<gameday_id>/swiss/reset/

    Full reset of the Swiss tournament: deletes the ``swiss`` config from
    the designer state and all Swiss-stage games (cascade removes their
    results) so setup can run again from scratch. Non-Swiss-stage games
    are untouched.

    Returns:
        200: {success: true, deleted_games: int}
        400: {error: str} (no Swiss setup on this gameday)
    """

    permission_classes = [
        legacy_message(
            CanPermission(
                "gameday.edit",
                per_object=True,
                legacy=IsAuthenticated & GamedayOwnerOrStaff,
            ),
            SWISS_DETAIL,
        )
    ]

    def post(self, request, gameday_id):
        gameday = _get_swiss_write_gameday(self, request, gameday_id)
        if gameday.status != Gameday.STATUS_DRAFT:
            return Response(
                {"error": "Swiss reset is only available in draft status"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            with audited_write(request, "gameday.edit", gameday):
                deleted_games = SwissTournamentService(gameday).reset()
        except SwissTournamentError:
            logger.exception("Swiss reset failed for gameday %s", gameday.pk)
            return Response(
                {"error": _SWISS_RESET_ERROR}, status=status.HTTP_400_BAD_REQUEST
            )
        return Response({"success": True, "deleted_games": deleted_games})


@extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
class SwissRoundTimesView(APIView):
    """
    POST /api/designer/gamedays/<gameday_id>/swiss/round-times/
    Body: {round_start_overrides: {round: "HH:MM"}}

    Updates only ``config["roundStartTimes"]``; already-generated games keep
    their scheduled times (future-rounds-only: generation consumes the plan
    at materialize time).

    Returns:
        200: {success: true, roundStartTimes: {...}}
        400: {error: str} (no Swiss setup, unknown round, or bad time)
    """

    permission_classes = [
        legacy_message(
            CanPermission(
                "gameday.edit",
                per_object=True,
                legacy=IsAuthenticated & GamedayOwnerOrStaff,
            ),
            SWISS_DETAIL,
        )
    ]

    def post(self, request, gameday_id):
        gameday = _get_swiss_write_gameday(self, request, gameday_id)
        if gameday.status != Gameday.STATUS_DRAFT:
            return Response(
                {"error": "Swiss round times can only be changed in draft status"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = SwissRoundTimesRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"error": _flatten_errors(serializer.errors, "invalid round times")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            with audited_write(request, "gameday.edit", gameday):
                times = SwissTournamentService(gameday).update_round_times(
                    **serializer.validated_data
                )
        except SwissTournamentError:
            logger.exception(
                "Swiss round times update failed for gameday %s", gameday.pk
            )
            return Response(
                {"error": _SWISS_ROUND_TIMES_ERROR},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({"success": True, "roundStartTimes": times})
