"""Game- and result-level API views.

Split out of ``gamedays/api/views.py``; the gameday-level views (ViewSet,
publish, schedule) live in ``gamedays/api/gameday_views.py`` and the result
edit itself in ``gamedays/service/result_update_service.py``.
"""

from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from django.utils.functional import SimpleLazyObject
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.generics import RetrieveUpdateAPIView
from rest_framework.permissions import IsAuthenticatedOrReadOnly
from rest_framework.response import Response
from rest_framework.views import APIView

from core.authz.drf import CanPermission
from gamedays.api.serializers import GameOfficialSerializer, GameinfoSerializer
from gamedays.api.write_guards import (
    GAME_WRITE_AUTHENTICATION,
    audited_game_write,
    authorize_game_write,
    record_game_write,
)
from gamedays.models import Gameinfo, GameOfficial
from gamedays.permissions import (
    INLINE_REFUSAL,
    GamedayOwnerOrStaff,
    IsAuthenticatedOrGamedayOwnerOrStaff,
    audited_write,
    legacy_message,
)
from gamedays.serializers.game_results import (
    GameInfoSerializer,
    GameResultsUpdateSerializer,
)
from gamedays.service import officials_hooks
from gamedays.service.draft_visibility import (
    ActorDependentMixin,
    hide_drafts,
    raise_if_game_hidden,
)
from gamedays.service import result_update_service
from gamedays.service.game_status import release_lock_if_planned
from core.authz import REFUSED_DETAIL, decide
from core.serializer_utils import Obfuscator
from gamedays.permissions import authz_actor
from rest_framework.exceptions import PermissionDenied


def _finished(status) -> bool:
    return str(status or "").strip().lower() == Gameinfo.STATUS_COMPLETED


def _reopens(game, data) -> bool:
    """The write takes a finished game out of ``beendet``."""
    return _finished(game.status) and not _finished(data.get("status", game.status))


class GameinfoUpdateAPIView(ActorDependentMixin, RetrieveUpdateAPIView):
    permission_classes = [IsAuthenticatedOrGamedayOwnerOrStaff]
    serializer_class = GameinfoSerializer

    def perform_update(self, serializer):
        game = serializer.instance
        if _reopens(game, serializer.validated_data) and not decide(
            authz_actor(self.request),
            "game.score",
            game,
            legacy=lambda: True,
        ):
            # D46: a finished game is the league admin's; reopening it here
            # would also free its device lock for any playing team
            raise PermissionDenied(REFUSED_DETAIL)
        # a game put back to "Geplant" is free for every device again (R3-4)
        release_lock_if_planned(serializer.save())

    def get_queryset(self):
        queryset = Gameinfo.objects.prefetch_related("gameresult_set")
        if self.request.method in ("GET", "HEAD"):
            queryset = hide_drafts(queryset, authz_actor(self.request), "gameday__")
        return queryset


class GameOfficialCreateOrUpdateView(ActorDependentMixin, RetrieveUpdateAPIView):
    # The crew is written by whoever scores the game, not by the gameday's
    # staff or author: the scorecard PUTs it on "Spiel starten" right before
    # the setup PUT and aborts on failure (#1634). So the write is decided by
    # ``game.score`` on the game, like the setup (R3-4); a crew row gives no
    # rights (D30), so this widens nothing. ``game.score`` covers every holder
    # of ``game.assign_officials`` on an open game; a finished game's crew is
    # the league admin's. While ``scoring`` is off the legacy class (the DRF
    # default ``IsAuthenticatedOrReadOnly``) still decides.
    authentication_classes = GAME_WRITE_AUTHENTICATION
    permission_classes = [
        CanPermission("game.score", per_object=True, legacy=IsAuthenticatedOrReadOnly)
    ]
    serializer_class = GameOfficialSerializer
    queryset = GameOfficial.objects.all()

    def get(self, request, *args, **kwargs):
        game_id = kwargs.get("pk")
        raise_if_game_hidden(authz_actor(request), game_id)
        # R38 (W5 R5-3): the crew's names as the caller may see them, the same
        # decision the PUT below takes (D37: the officiating team and the teams
        # playing that day; X9: the referees signed up for the gameday; the
        # game's league admin and the officials department). The game is named
        # lazily: while the `officials` area is off, today's answer (every
        # caller, anonymous included) is decided without loading it.
        game = SimpleLazyObject(
            lambda: Gameinfo.objects.select_related("gameday")
            .filter(pk=game_id)
            .first()
        )
        unmasked = decide(
            authz_actor(request), "officials.read_unmasked", game, legacy=lambda: True
        )
        try:
            officials = list(
                GameOfficial.objects.filter(gameinfo_id=game_id)
                .select_related("official")
                .order_by("pk")
            )
            serializer = GameOfficialSerializer(instance=officials, many=True)
            # The scorecard cannot read a licence from the officials team's
            # directory alone: a guest belongs to another team, and a directory
            # loaded before the person was created is stale. Answer the licence
            # with the crew itself - one bulk query for all rows.
            licenses = officials_hooks.current_licenses(
                row.official_id for row in officials if row.official_id is not None
            )
            data = []
            for row, official in zip(serializer.data, officials):
                official_id = row.get("official")
                license_data = (
                    licenses[official_id] if official_id is not None else None
                )
                data.append(_shown({**row, **(license_data or {})}, official, unmasked))
            return Response(data, status=status.HTTP_200_OK)
        except GameOfficial.DoesNotExist:
            raise NotFound(
                detail=_("gamedays.api.no_officials_found") % {"id": game_id}
            )

    def update(self, request, *args, **kwargs):
        pk = kwargs.get("pk")
        game = get_object_or_404(Gameinfo.objects.select_related("gameday"), pk=pk)
        authorize_game_write(request, game)

        # R38: the answer shows names as the caller may see them; the stored
        # row keeps the real one (``_unmask_linked_name``)
        unmasked = decide(
            authz_actor(request), "officials.read_unmasked", game, legacy=lambda: True
        )
        if not isinstance(request.data, list) or not all(
            isinstance(item, dict) and item.get("position") for item in request.data
        ):
            raise ValidationError({"detail": _("gamedays.api.crew_must_be_list")})
        response_data = []
        with audited_game_write(request):
            for item in request.data:
                official, _created = GameOfficial.objects.get_or_create(
                    gameinfo_id=pk, position=item["position"]
                )
                serializer = GameOfficialSerializer(instance=official, data=item)
                if serializer.is_valid():
                    row = serializer.save()
                    _unmask_linked_name(row)
                    response_data.append(_shown(serializer.data, row, unmasked))
                else:
                    if response_data:
                        # the rows written before this one stay: audit them (D5)
                        record_game_write(request)
                    return Response(
                        serializer.errors, status=status.HTTP_400_BAD_REQUEST
                    )
            record_game_write(request)
        return Response(response_data, status=status.HTTP_200_OK)


# What ``core.serializer_utils.Obfuscator`` leaves of a name ("R****").
MASK = "****"


def _unmask_linked_name(row: GameOfficial) -> None:
    """Store a linked official's real name, never the masked one (R38).

    A scorer without ``officials.read_unmasked`` picks people from a masked
    list, and the scorecard sends the name it showed. The link names the
    person, so a masked name is replaced by theirs instead of being stored
    for good. Names are only masked once the ``officials`` area is on.
    """
    if row.official_id is None or MASK not in (row.name or ""):
        return
    person = row.official
    row.name = " ".join(part for part in (person.first_name, person.last_name) if part)
    row.save(update_fields=["name"])


def _shown(data, row: GameOfficial, unmasked: bool) -> dict:
    """A written crew row as the caller may see it: a linked official's name
    masked without ``officials.read_unmasked`` (R38), in the picker's form."""
    if unmasked or row.official_id is None:
        return data
    person = row.official
    return {
        **data,
        "name": " ".join(
            Obfuscator.obfuscate(part)
            for part in (person.first_name, person.last_name)
            if part
        ),
    }


@extend_schema(request=OpenApiTypes.OBJECT, responses=GameInfoSerializer)
class GameResultUpdateAPIView(APIView):
    permission_classes = [
        legacy_message(
            CanPermission("gameday.edit", per_object=True, legacy=GamedayOwnerOrStaff),
            INLINE_REFUSAL,
        )
    ]

    def patch(self, request, *args, **kwargs):
        # Resolved on ``gamedays.api.views`` because the cross-app projection
        # tests patch it there; the module re-exports this package's names.
        from gamedays.api import views as views_module

        pk = kwargs.get("pk")
        game = get_object_or_404(Gameinfo, pk=pk)
        # a result edit is ``gameday.edit`` on the game's gameday (D36)
        self.check_object_permissions(request, game.gameday)
        gameday_param = request.data.get("gameday")
        if gameday_param is not None:
            try:
                gameday_id = int(gameday_param)
            except (TypeError, ValueError):
                raise ValidationError(
                    {"gameday": _("gamedays.api.result_gameday_invalid")}
                )
            if gameday_id != game.gameday_id:
                raise ValidationError(
                    {"gameday": _("gamedays.api.result_gameday_mismatch")}
                )

        try:
            with audited_write(request, "gameday.edit", game.gameday):
                game = result_update_service.update_game_result(
                    game,
                    halftime_score=request.data.get("halftime_score"),
                    final_score=request.data.get("final_score"),
                    author=request.user,
                    record_correction=views_module.record_result_correction,
                )
        except result_update_service.ResultUpdateError as error:
            return Response(
                {"detail": error.detail}, status=status.HTTP_400_BAD_REQUEST
            )

        return Response(GameInfoSerializer(game).data, status=status.HTTP_200_OK)


@extend_schema(request=GameResultsUpdateSerializer, responses={200: None})
class GameResultsUpdateView(APIView):
    """Update game results for a specific game"""

    permission_classes = [
        legacy_message(
            CanPermission("gameday.edit", per_object=True, legacy=GamedayOwnerOrStaff),
            INLINE_REFUSAL,
        )
    ]

    def post(self, request, gameday_pk=None, game_pk=None):
        """POST /api/gamedays/{gameday_id}/games/{game_id}/results/"""
        try:
            game = Gameinfo.objects.get(pk=game_pk, gameday_id=gameday_pk)
        except Gameinfo.DoesNotExist:
            return Response(
                {"error": _("gamedays.api.game_not_found_error")},
                status=status.HTTP_404_NOT_FOUND,
            )

        self.check_object_permissions(request, game.gameday)

        serializer = GameResultsUpdateSerializer(game, data=request.data)
        if serializer.is_valid():
            with audited_write(request, "gameday.edit", game.gameday):
                serializer.save()
            return Response(status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
