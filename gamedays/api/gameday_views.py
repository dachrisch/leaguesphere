"""Gameday-level API views: the ViewSet, list/detail, publish, schedule, meta.

Result edits live in ``gamedays/api/result_views.py``.
"""

import hashlib
import json
import logging
from collections import OrderedDict
from copy import copy
from datetime import datetime

from django.conf import settings
from django.db.models import Count, Max
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from django.utils.decorators import method_decorator
from django.views.decorators.http import condition
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.filters import SearchFilter
from rest_framework.generics import ListAPIView, RetrieveUpdateAPIView
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import SAFE_METHODS, AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from gamedays.api.serializers import (
    GamedayListSerializer,
    GamedaySerializer,
    LeagueSerializer,
    SeasonSerializer,
    TeamSerializer,
)
from gamedays.models import Gameday, Gameinfo, Gameresult, League, Season, Team
from core.authz import REFUSED_DETAIL, decide
from core.authz.drf import CanPermission
from gamedays.permissions import (
    INLINE_REFUSAL,
    GamedayOwnerOrStaff,
    MayCreateGamedayLegacy,
    audited_write,
    authz_actor,
    is_staff_or_author,
    legacy_message,
    target_league_allowed,
)
from gamedays.serializers.game_results import (
    GameInfoListSerializer,
)
from gamedays.service.draft_visibility import (
    ActorDependentMixin,
    raise_if_gameday_hidden,
    visible_scope,
)
from gamedays.api.write_guards import require_json_object
from gamedays.service import designer_hooks
from gamedays.service.designer_hooks import AutoAssignOfficialsError
from gamedays.service.gameday_publish_service import (
    AlreadyMigrated,
    DesignerStateLocked,
    PublishConflict,
    PublishRejected,
    build_migration_plan,
    designer_state_payload,
    is_canvas,
    publish_gameday,
    save_designer_state,
)
from gamedays.service.gameday_service import (
    TABLE_HEADERS,
    GamedayService,
    HtmlAndJsonRendering,
)
from gamedays.service.gameday_settings import (
    DIFF,
    PA,
    PF,
    STANDING,
    TEAM_DESCRIPTION,
    WIN_POINTS,
)

# Keep the historical logger name: log-based checks and monitoring key on
# ``gamedays.api.views``, which is where this view used to live.
logger = logging.getLogger("gamedays.api.views")


def target_league(serializer):
    """The league id a gameday write puts the gameday into, if it names one."""
    league = serializer.validated_data.get("league")
    return getattr(league, "pk", None)


def league_or_none(league_id):
    return League(pk=league_id) if league_id is not None else None


def save_gameday_update(request, serializer):
    """Save a gameday update; moving it to another league also needs
    ``gameday.edit`` there (R3-2), and is audited in both leagues (D5)."""
    gameday = serializer.instance
    league = target_league(serializer)
    if not target_league_allowed(request, "gameday.edit", league, gameday.league_id):
        raise PermissionDenied(REFUSED_DETAIL)
    moved_to = league if league not in (None, gameday.league_id) else None
    with audited_write(
        request, "gameday.edit", gameday, league=league_or_none(moved_to)
    ):
        serializer.save()


def gameday_list_date():
    """The day the today list (/api/gameday/list/) is scoped to.

    Shared by the view and its ETag: the list is the gamedays of one day, so the
    day is part of what the response is. Without it a client that cached
    yesterday's (maybe empty) list sends yesterday's ETag and gets a 304 today.
    """
    if settings.DEBUG:
        return settings.DEBUG_DATE
    return datetime.today().date()


def generate_gameday_list_etag(request):
    """Generate ETag for gameday list based on query parameters and gameday state.

    Must change whenever the list response would change: a new/deleted gameday
    (count), a field edit on an existing one -- name, status, league, season,
    etc. (max updated_at) -- or another day for the today list (the view's date
    filter). The pk of the newest row alone doesn't cover the field-edit case:
    publishing gameday N doesn't create a new row, so the pk-only ETag stayed
    identical across the publish and clients kept serving their pre-publish
    cached body via a stale 304.
    """
    # Include query parameters in ETag
    etag_data = request.GET.urlencode() or "all"

    # The actor's draft scope is part of the input (R0-3): drafts depend on who
    # asks, so one URL must not carry one ETag for two different bodies.
    # R5-1: the aggregate is taken over the same visible queryset the view
    # returns, and the request actor is shared with the view (one rule lookup).
    actor = authz_actor(request)
    aggregate = Gameday.objects.visible_to(actor).aggregate(
        count=Count("pk"), latest_update=Max("updated_at")
    )
    etag_data += f":{aggregate['count']}:{aggregate['latest_update']}"
    etag_data += f":scope={visible_scope(actor)}"
    etag_data += f":day={gameday_list_date().isoformat()}"

    return f'"{hashlib.md5(etag_data.encode()).hexdigest()}"'


def generate_gameday_games_etag(request, gameday_pk=None):
    """Generate ETag for gameday games list based on game/result state.

    Must change whenever the games response would change: a new/deleted game
    on re-publish (count), or an in-place edit on an existing row -- a score
    edit on Gameresult (fh/sh/pa) or a status edit on Gameinfo (max
    updated_at). The pk of the newest result alone doesn't cover that last
    case: live scoring edits existing rows in place, so the pk-only ETag
    stayed identical across score updates and clients kept serving their
    pre-update cached body via a stale 304.
    """
    try:
        Gameday.objects.visible_to(authz_actor(request)).get(pk=gameday_pk)
    except Gameday.DoesNotExist:
        # Stable ETag for a missing (or, for this actor, hidden) gameday; the
        # view still returns its 404.
        return '""'
    games = Gameinfo.objects.filter(gameday=gameday_pk).aggregate(
        count=Count("pk"), latest=Max("updated_at")
    )
    latest_result = Gameresult.objects.filter(gameinfo__gameday=gameday_pk).aggregate(
        latest=Max("updated_at")
    )["latest"]
    etag_data = (
        f"{gameday_pk}:{games['count']}:{games['latest']}:{latest_result}"
        f":scope={visible_scope(authz_actor(request))}"
    )
    return f'"{hashlib.md5(etag_data.encode()).hexdigest()}"'


class StandardResultsSetPagination(PageNumberPagination):
    page_size = 100
    page_size_query_param = "page_size"
    max_page_size = 1000


class GamedayViewSet(ActorDependentMixin, viewsets.ModelViewSet):
    serializer_class = GamedaySerializer
    pagination_class = StandardResultsSetPagination
    queryset = Gameday.objects.all()
    permission_classes = [AllowAny]

    # Reads stay public (public gameday pages / dashboards); mutating a gameday
    # — including its resource URLs, which render on gameday pages — requires an
    # authenticated user to prevent anonymous tampering / link injection.
    WRITE_ACTIONS = (
        "create",
        "update",
        "partial_update",
        "destroy",
        "publish",
        "designer_state",
    )

    def get_permissions(self):
        if self.action == "create":
            # D15 until ``gamedays`` is on: staff and users who authored a
            # gameday before; ``create`` has no object. The legacy rule keeps
            # its own refusal text.
            return [
                legacy_message(
                    CanPermission("gameday.create", legacy=MayCreateGamedayLegacy),
                    MayCreateGamedayLegacy.message,
                )
            ]
        if self.action in self.WRITE_ACTIONS and self.request.method not in (
            SAFE_METHODS
        ):
            # update, publish, designer state, delete: ``gameday.edit`` on the
            # gameday (D36: its author keeps it). A designer-state GET stays a
            # read, as before.
            return [
                legacy_message(
                    CanPermission(
                        "gameday.edit", per_object=True, legacy=GamedayOwnerOrStaff
                    )
                )
            ]
        return [AllowAny()]

    def get_serializer_class(self):
        if self.action == "list":
            return GamedayListSerializer
        return GamedaySerializer

    @method_decorator(condition(etag_func=generate_gameday_list_etag))
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def get_object(self):
        # one object (and one object check, one decide()) per request: update
        # and destroy look the gameday up before their super() does again
        if getattr(self, "_gameday", None) is None:
            self._gameday = super().get_object()
        return self._gameday

    def perform_create(self, serializer):
        league = target_league(serializer)
        if not target_league_allowed(self.request, "gameday.create", league):
            raise PermissionDenied(REFUSED_DETAIL)
        with audited_write(
            self.request, "gameday.create", league=league_or_none(league)
        ) as write:
            write.obj = serializer.save(author=self.request.user)

    def perform_update(self, serializer):
        save_gameday_update(self.request, serializer)

    def perform_destroy(self, instance):
        # a copy: the delete clears the instance's pk before the audit reads it
        with audited_write(self.request, "gameday.edit", copy(instance)):
            instance.delete()

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.status != Gameday.STATUS_DRAFT:
            return Response(
                {"detail": _("gamedays.api.gameday_published_cannot_delete")},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        # Unlocking (-> DRAFT) is what enables a destructive re-publish. Refuse it
        # when the gameday already has entered results so those cannot be wiped.
        instance = self.get_object()
        new_status = request.data.get("status")
        if (
            instance.status != Gameday.STATUS_DRAFT
            and new_status == Gameday.STATUS_DRAFT
            and instance.has_entered_results()
        ):
            return Response(
                {"detail": _("gamedays.api.gameday_unlock_with_results")},
                status=status.HTTP_409_CONFLICT,
            )
        return super().update(request, *args, **kwargs)

    def get_queryset(self):
        queryset = (
            Gameday.objects.all()
            .select_related("season", "league", "author", "designer_state")
            .order_by("date", "name", "pk")
        )
        if self._hides_drafts():
            queryset = queryset.visible_to(authz_actor(self.request))
        search = self.request.query_params.get("search", "")
        if search:
            if ":" in search:
                key, value = search.split(":", 1)
                key = key.lower().strip()
                value = value.strip()
                if key == "season":
                    queryset = queryset.filter(season__name__icontains=value)
                elif key == "status":
                    queryset = queryset.filter(status__iexact=value)
            else:
                queryset = queryset.filter(name__icontains=search)
        has_designer_state = self.request.query_params.get("has_designer_state")
        if has_designer_state is not None:
            wants_state = has_designer_state.lower() in ("true", "1", "yes")
            queryset = queryset.filter(designer_state__isnull=not wants_state)
        return queryset

    def _hides_drafts(self) -> bool:
        """Drafts are hidden on the public reads; writes keep their own 401/403
        (permission classes) so their answers do not change. ``migration_plan``
        is a GET that exposes results, but a hidden draft must 404 like every
        other detail route (R5-1), before its own 403."""
        return self.action in ("list", "retrieve", "migration_plan") or (
            self.action == "designer_state" and self.request.method in ("GET", "HEAD")
        )

    @staticmethod
    def _has_entered_results(gameday) -> bool:
        """True if the gameday holds played-game data that regenerating the schedule
        would destroy. Delegates to the model so publish, unlock and the serialized
        ``has_results`` flag all share one definition."""
        return gameday.has_entered_results()

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        gameday = self.get_object()
        try:
            with audited_write(request, "gameday.edit", gameday):
                publish_gameday(gameday, sync_canvas=True, forbid_entered_results=True)
        except PublishConflict as error:
            return Response({"detail": error.detail}, status=status.HTTP_409_CONFLICT)
        except PublishRejected as error:
            payload = {"detail": error.detail}
            if error.issues is not None:
                payload["issues"] = error.issues
            return Response(payload, status=status.HTTP_400_BAD_REQUEST)

        return Response(GamedaySerializer(gameday).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["get", "put"], url_path="designer-state")
    def designer_state(self, request, pk=None):
        gameday = self.get_object()
        if request.method == "GET":
            return Response({"state_data": designer_state_payload(gameday)})

        # The action allows only GET (returns above) and PUT.
        if request.method == "PUT":  # pragma: no branch -- only GET/PUT are routed here
            require_json_object(request.data)
            if not is_canvas(request.data.get("state_data", {})):
                raise ValidationError(
                    {"state_data": _("gamedays.api.designer_state_invalid")}
                )
            try:
                with audited_write(request, "gameday.edit", gameday):
                    state_data = save_designer_state(
                        gameday, request.data.get("state_data", {}), request.user
                    )
            except DesignerStateLocked:
                # The exception text stays in the server log; the response
                # carries the fixed reason (CodeQL py/stack-trace-exposure).
                logger.exception(
                    "Designer state update rejected for gameday %s", gameday.pk
                )
                return Response(
                    {"detail": _("gamedays.api.designer_state_locked")},
                    status=status.HTTP_403_FORBIDDEN,
                )
            return Response({"state_data": state_data})

    @action(detail=True, methods=["get"], url_path="migration-plan")
    def migration_plan(self, request, pk=None):
        # Deliberately NOT gated via WRITE_ACTIONS/get_permissions: those
        # allow SAFE_METHODS through unconditionally (public reads are the
        # point for the rest of this viewset), but this plan exposes real
        # team-to-slot mappings from the gameday's actual results, so it
        # needs the write-style ownership check even though it's a GET. It
        # asks ``gameday.edit`` itself, so an anonymous caller on a visible
        # gameday gets its 403 (a permission class would answer 401); a hidden
        # draft 404s in ``get_object`` first (R5-1). Once ``gamedays`` is on, a
        # league admin without ``is_staff`` may run it (R3-2).
        gameday = self.get_object()
        user = request.user
        if not decide(
            authz_actor(request),
            "gameday.edit",
            gameday,
            legacy=lambda: user.is_authenticated and is_staff_or_author(user, gameday),
        ):
            return Response(
                {"detail": _("gamedays.api.permission_denied")},
                status=status.HTTP_403_FORBIDDEN,
            )

        from gamedays.service.gameday_migration_service import GamedayMigrationError

        try:
            plan = build_migration_plan(gameday)
        except AlreadyMigrated:
            # Fixed details; the exception text only goes to the server log
            # (CodeQL py/stack-trace-exposure).
            logger.exception(
                "Migration plan requested for migrated gameday %s", gameday.pk
            )
            return Response(
                {"detail": _("gamedays.api.gameday_already_migrated")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except GamedayMigrationError:
            logger.exception("Migration plan failed for gameday %s", gameday.pk)
            return Response(
                {"detail": _("gamedays.api.migration_plan_failed")},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(plan, status=status.HTTP_200_OK)


class GamedayListAPIView(ActorDependentMixin, ListAPIView):
    serializer_class = GamedaySerializer
    queryset = Gameday.objects.all()

    @method_decorator(condition(etag_func=generate_gameday_list_etag))
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        queryset = (
            Gameday.objects.select_related("league", "season", "author")
            .visible_to(authz_actor(self.request))
            .order_by("date", "pk")
        )
        return queryset.filter(date=gameday_list_date())


class GamedayRetrieveUpdate(ActorDependentMixin, RetrieveUpdateAPIView):
    serializer_class = GamedaySerializer

    def get_permissions(self):
        if self.request.method in SAFE_METHODS:
            return [AllowAny()]  # the public read, drafts hidden below
        return [
            legacy_message(
                CanPermission(
                    "gameday.edit", per_object=True, legacy=GamedayOwnerOrStaff
                )
            )
        ]

    def perform_update(self, serializer):
        save_gameday_update(self.request, serializer)

    def get_queryset(self):
        queryset = Gameday.objects.select_related("league", "season", "author")
        if self.request.method in ("GET", "HEAD"):
            queryset = queryset.visible_to(authz_actor(self.request))
        return queryset


@extend_schema(responses=OpenApiTypes.OBJECT)
class GamedayScheduleView(ActorDependentMixin, APIView):
    # noinspection PyMethodMayBeStatic
    def get(self, request: Request, *args, **kwargs):
        raise_if_gameday_hidden(authz_actor(request), kwargs["pk"])
        gs = GamedayService.create(kwargs["pk"])
        get = request.query_params.get("get")
        response = json.dumps(
            {"error": _("gamedays.api.schedule_get_parameter_required")}
        )
        orient = request.query_params.get("orient")
        orient = "index" if orient is None else orient
        if get == "schedule":
            response = gs.get_schedule_data().to_json(orient=orient)
        elif get == "qualify":
            qualify_table = gs.get_qualify_table()
            if not isinstance(qualify_table, HtmlAndJsonRendering):
                qualify_table = qualify_table[
                    [STANDING, TEAM_DESCRIPTION, WIN_POINTS, PF, PA, DIFF]
                ]
                qualify_table = qualify_table.rename(
                    columns={
                        column: _(header) for column, header in TABLE_HEADERS.items()
                    }
                )
            response = qualify_table.to_json(orient="split")
        elif get == "final":
            final_table = gs.get_final_table()
            if not isinstance(final_table, HtmlAndJsonRendering):
                final_table = final_table[[TEAM_DESCRIPTION, WIN_POINTS, PF, PA, DIFF]]
                final_table = final_table.rename(
                    columns={
                        column: _(header) for column, header in TABLE_HEADERS.items()
                    }
                )
            response = final_table.to_json(orient="split")
        return Response(json.loads(response, object_pairs_hook=OrderedDict))


@extend_schema(request=None, responses=GamedaySerializer)
class GamedayPublishAPIView(APIView):
    permission_classes = [
        legacy_message(
            CanPermission("gameday.edit", per_object=True, legacy=GamedayOwnerOrStaff),
            INLINE_REFUSAL,
        )
    ]

    def post(self, request, *args, **kwargs):
        pk = kwargs.get("pk")
        gameday = get_object_or_404(Gameday, pk=pk)
        self.check_object_permissions(request, gameday)

        try:
            with audited_write(request, "gameday.edit", gameday):
                publish_gameday(
                    gameday, sync_canvas=False, forbid_entered_results=False
                )
        except PublishRejected as error:
            payload = {"detail": error.detail}
            if error.issues is not None:
                payload["issues"] = error.issues
            return Response(payload, status=status.HTTP_400_BAD_REQUEST)

        return Response(GamedaySerializer(gameday).data, status=status.HTTP_200_OK)


class SeasonViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Season.objects.all().order_by("-name")
    serializer_class = SeasonSerializer
    pagination_class = None


class LeagueViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = League.objects.prefetch_related("seasonleagueteam_set").order_by("name")
    serializer_class = LeagueSerializer
    pagination_class = None


class TeamViewSet(viewsets.ReadOnlyModelViewSet):
    """Team directory for LeagueSphere's own pages (share generator, search).

    Anonymous but internal. The public, cross-origin readable contract is
    /api/snapshot/?include=teams.
    """

    queryset = (
        Team.objects.select_related("club")
        .prefetch_related("name_history")
        .order_by("name")
    )
    serializer_class = TeamSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [SearchFilter]
    search_fields = ["name", "description", "display_name", "name_history__description"]

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        return queryset.distinct()


@extend_schema(responses=GameInfoListSerializer(many=True))
class GameResultsListView(ActorDependentMixin, APIView):
    """Get all games for a gameday"""

    @method_decorator(
        condition(
            etag_func=lambda request, gameday_pk=None: generate_gameday_games_etag(
                request, gameday_pk
            )
        )
    )
    def get(self, request, gameday_pk=None):
        """GET /api/gamedays/{gameday_id}/games/"""
        try:
            gameday = Gameday.objects.visible_to(authz_actor(request)).get(
                pk=gameday_pk
            )
        except Gameday.DoesNotExist:
            return Response(
                {"error": _("gamedays.api.gameday_not_found")},
                status=status.HTTP_404_NOT_FOUND,
            )

        games = Gameinfo.objects.filter(gameday=gameday).prefetch_related(
            "gameresult_set__team__name_history"
        )
        serializer = GameInfoListSerializer(
            games, many=True, context={"gameday_date": gameday.date}
        )
        return Response(serializer.data)


@extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
class AutoAssignOfficialsView(APIView):
    permission_classes = [
        legacy_message(
            CanPermission("gameday.edit", per_object=True, legacy=GamedayOwnerOrStaff),
            INLINE_REFUSAL,
        )
    ]

    def post(self, request, pk):
        gameday = get_object_or_404(Gameday, pk=pk)
        self.check_object_permissions(request, gameday)

        if gameday.status != "DRAFT":
            return Response(
                {"error": _("gamedays.api.gameday_must_be_draft")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            with audited_write(request, "gameday.edit", gameday):
                assignments, open_count = designer_hooks.auto_assign_officials(pk)
            return Response(
                {
                    "assigned_count": len(assignments),
                    "assignments": assignments,
                    "open_count": open_count,
                }
            )
        except AutoAssignOfficialsError as e:
            logger.warning("Auto-assign officials failed for gameday %s: %s", pk, e)
            return Response(
                {"error": _("gamedays.api.auto_assign_failed")},
                status=status.HTTP_400_BAD_REQUEST,
            )
