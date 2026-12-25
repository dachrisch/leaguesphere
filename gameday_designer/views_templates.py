"""Template, team and config views for the gameday designer API."""

import logging

from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from django.db.models import Q
from django.shortcuts import get_object_or_404, render
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from gamedays.models import Gameday, Team
from gameday_designer.models import ScheduleTemplate
from gameday_designer.service.placeholder_team import (
    get_or_create_placeholder_team,
)
from core.authz import ON, SHADOW, decide, mode_for, scopes_for, shadow_compare
from core.authz.drf import CanPermission
from gamedays.permissions import audited_write, authz_actor, legacy_message
from gameday_designer.permissions import (
    IsStaffOrReadOnly,
    StaffWrite,
    TemplateApply,
    TemplateWrite,
    may_edit_gameday,
    may_share,
    may_share_anywhere,
    request_may_share,
    write_action,
)
from gameday_designer.serializers import (
    ApplyTemplateRequestSerializer,
    ScheduleTemplateDetailSerializer,
    ScheduleTemplateListSerializer,
    TemplateApplicationSerializer,
    TemplateSlotSerializer,
)
from gameday_designer.service.template_actions import (
    TemplateActionError,
    apply_template,
    clone_template,
    preview_slots,
    save_template_from_designer,
    template_usage,
    validate_template,
)
from gameday_designer.service.template_application_service import ApplicationError

logger = logging.getLogger(__name__)

# Fixed client-facing messages per TemplateActionError.reason. The exception's
# own text stays in the server log (CodeQL py/stack-trace-exposure).
_TEMPLATE_ACTION_ERRORS = {
    "missing:name": "Missing required field: name",
    "missing:num_teams": "Missing required field: num_teams",
    "missing:num_fields": "Missing required field: num_fields",
    "missing:num_groups": "Missing required field: num_groups",
    "missing:slots": "Missing required field: slots",
    "num-teams": "num_teams must be a positive integer",
    "num-fields": "num_fields must be a positive integer",
    "game-duration": "game_duration must be an integer between 30 and 120",
    "sharing-staff": "Only staff can save templates as association or global.",
    "gameday": "Unknown gameday.",
    "slot": "Invalid slot data.",
    "num-groups": "num_groups must be a positive integer",
}
_TEMPLATE_ACTION_FALLBACK_ERROR = "The template could not be saved."


class TemplatePagination(PageNumberPagination):
    page_size = 1000


# The ``visibility`` area's canonical action (R5-2/R5-3, D12): ``mode_for`` keys
# its lookup off a catalogue action, and ``access.actions.ACTION_AREA`` maps
# ``gameday.read_draft`` to ``visibility``. A test pins that mapping, so moving
# the catalogue action fails the suite instead of silently gating nothing.
VISIBILITY_ACTION = "gameday.read_draft"
# The rollout map ``access.service.rollout.modes_for`` caches on the actor for
# the request: ``{(scope_key, area): mode}``. Reading it is how a lower app
# sees the switch per league without importing ``access``; ``mode_for`` loads
# and caches it (one query, as ``gamedays.service.draft_visibility`` does).
_ROLLOUT_KEY = "rollout"


def _visibility_modes(actor) -> dict:
    """``{league_id: mode}`` for leagues with a ``visibility`` row, one query.

    A league without a row is *off*. The map is this request's cached rollout
    load, so the call costs one query the first time and nothing after.
    """
    if _ROLLOUT_KEY not in actor.cache:
        # prime the shared per-request map through the port (one query, or none
        # when no policy/rows are registered: then everything is off)
        mode_for(actor, VISIBILITY_ACTION, None, None)
    cached = actor.cache.get(_ROLLOUT_KEY) or {}
    modes = {}
    for (scope_key, area), mode in cached.items():
        if area != "visibility" or scope_key == "sys":
            continue
        try:
            modes[int(scope_key.split(":", 1)[1])] = mode
        except (AttributeError, IndexError, ValueError):
            # scope_key is model-owned (`league:<id>`); a malformed one is no row
            continue
    return modes


def private_templates_q(actor, user) -> Q:
    """The PRIVATE templates the actor may see besides their own (R5-3).

    A private template belongs to its league (R3-8): with the ``visibility``
    area *on* for that league, the holder of ``template.share`` there (its
    league admin) sees it, and a platform grant (``SYSTEM_ADMIN``) sees every
    league's. Another league's admin gets nothing. A template without a league
    follows the platform ``misc`` row (R3-8), and the ``visibility`` area has
    no platform row, so this rule leaves it with the owner and staff. *Shadow*
    keeps today's library and records the comparison for the R43 evidence (one
    ids query).
    """
    modes = _visibility_modes(actor)
    shadow_leagues = sorted(
        league_id for league_id, mode in modes.items() if mode == SHADOW
    )
    on_leagues = sorted(league_id for league_id, mode in modes.items() if mode == ON)
    if not shadow_leagues and not on_leagues:
        return Q(pk__in=[])
    shared = scopes_for(actor, "template.share")
    if shadow_leagues:
        _record_template_shadow(actor, shared, shadow_leagues, user)
    if not on_leagues:
        return Q(pk__in=[])
    if shared.platform:
        return Q(sharing=ScheduleTemplate.SHARING_PRIVATE, league_id__in=on_leagues)
    mine = [league_id for league_id in on_leagues if league_id in shared.league_ids]
    if not mine:
        return Q(pk__in=[])
    return Q(sharing=ScheduleTemplate.SHARING_PRIVATE, league_id__in=mine)


def _record_template_shadow(actor, shared, league_ids, user) -> None:
    """Record the private templates of the *shadow* leagues (R5-3, D33)."""
    rows = ScheduleTemplate.objects.filter(
        sharing=ScheduleTemplate.SHARING_PRIVATE, league_id__in=league_ids
    ).values_list("pk", "league_id", "created_by_id")
    for pk, league_id, created_by_id in rows:
        legacy = bool(user.is_authenticated and created_by_id == user.pk)
        new = bool(shared.platform or league_id in shared.league_ids)
        shadow_compare(
            actor,
            VISIBILITY_ACTION,
            ScheduleTemplate(pk=pk, league_id=league_id),
            league_id,
            legacy,
            new,
        )


@login_required
def index(request):
    """Render the Gameday Designer React app."""
    return render(request, "gameday_designer/index.html")


class ScheduleTemplateViewSet(viewsets.ModelViewSet):
    """
    ViewSet for ScheduleTemplate CRUD and custom actions.

    Endpoints:
    - GET /templates/ - List templates
    - POST /templates/ - Create template
    - GET /templates/{id}/ - Retrieve template
    - PUT/PATCH /templates/{id}/ - Update template
    - DELETE /templates/{id}/ - Delete template
    - POST /templates/{id}/apply/ - Apply template to gameday
    - POST /templates/{id}/clone/ - Clone template
    - GET /templates/{id}/validate/ - Validate template
    - GET /templates/{id}/preview/ - Preview schedule
    - GET /templates/{id}/usage/ - Usage statistics
    """

    queryset = ScheduleTemplate.objects.all()
    permission_classes = [IsStaffOrReadOnly]
    pagination_class = TemplatePagination

    def get_permissions(self):
        if self.action in ("create", "save_from_designer", "clone"):
            return [IsAuthenticated()]
        if self.action in ("update", "partial_update", "destroy", "apply"):
            # the owner, else the sharing level's action (D39, R3-8); apply
            # adds the gameday half in the action (C-87), where the body's
            # gameday exists
            write = TemplateApply if self.action == "apply" else TemplateWrite
            return [
                write(
                    share=legacy_message(
                        CanPermission(
                            "template.share", per_object=True, legacy=StaffWrite
                        ),
                    ),
                    share_global=legacy_message(
                        CanPermission(
                            "template.share_global", per_object=True, legacy=StaffWrite
                        ),
                    ),
                )
            ]
        return [IsStaffOrReadOnly()]

    def get_serializer_class(self):
        """
        Return appropriate serializer based on action.

        List uses lightweight serializer, detail uses full serializer with nested data.
        """
        if self.action == "list":
            return ScheduleTemplateListSerializer
        return ScheduleTemplateDetailSerializer

    def get_queryset(self):
        """
        Filter templates based on sharing settings:
        - GLOBAL templates (visible to everyone)
        - ASSOCIATION templates (visible to all authenticated users, but restricted write)
        - PRIVATE templates (visible to creator and staff; R5-3: also the
          template's league admin while the ``visibility`` area is *on*)
        Staff users see all templates.

        Supports ?sharing=personal|association|global to narrow results further.
        """
        user = self.request.user

        # Staff sees everything
        if user and user.is_authenticated and user.is_staff:
            queryset = ScheduleTemplate.objects.all().select_related(
                "association", "created_by", "updated_by"
            )
        else:
            # Base query: Global templates are ALWAYS visible
            query = Q(sharing=ScheduleTemplate.SHARING_GLOBAL)

            if user and user.is_authenticated:
                from gamedays.models import UserProfile

                try:
                    profile = UserProfile.objects.get(user=user)
                    user_association = (
                        profile.team.association if profile.team else None
                    )
                except UserProfile.DoesNotExist:
                    user_association = None

                # Templates owned by this user are always visible, regardless of sharing tier
                query |= Q(created_by=user)

                # Add association templates (restricted to user's association)
                if user_association:
                    query |= Q(
                        association=user_association,
                        sharing=ScheduleTemplate.SHARING_ASSOCIATION,
                    )

                # R5-3: a private template belongs to its league - its league
                # admin sees it while that league's `visibility` area is *on*.
                query |= private_templates_q(authz_actor(self.request), user)

            # Support filtering by association if provided in query params
            assoc_id = self.request.query_params.get("association")
            if assoc_id:
                query |= Q(
                    association_id=assoc_id,
                    sharing=ScheduleTemplate.SHARING_ASSOCIATION,
                )

            queryset = (
                ScheduleTemplate.objects.filter(query)
                .distinct()
                .select_related("association", "created_by", "updated_by")
            )

        # Apply ?sharing= query param to narrow results
        sharing_param = self.request.query_params.get("sharing")
        if sharing_param == "personal":
            queryset = queryset.filter(
                sharing=ScheduleTemplate.SHARING_PRIVATE, created_by=user
            )
        elif sharing_param == "association":
            queryset = queryset.filter(sharing=ScheduleTemplate.SHARING_ASSOCIATION)
        elif sharing_param == "global":
            queryset = queryset.filter(sharing=ScheduleTemplate.SHARING_GLOBAL)

        return queryset

    def perform_create(self, serializer):
        """
        Create template, auto-populating created_by and updated_by.

        Serializer handles this, but we ensure it's set.
        """
        serializer.save()

    def perform_update(self, serializer):
        """
        Update template, auto-populating updated_by.

        Serializer handles this, but we ensure it's set. A system admin's
        write in a league that is *on* is audited (D5).
        """
        template = serializer.instance
        with audited_write(self.request, write_action(template), template):
            serializer.save()

    def perform_destroy(self, instance):
        """Delete the template; a system admin's delete is audited (D5)."""
        with audited_write(self.request, write_action(instance), instance):
            instance.delete()

    @action(
        detail=True,
        methods=["post"],
        serializer_class=ApplyTemplateRequestSerializer,
    )
    def apply(self, request, pk=None):
        """
        Apply template to a gameday.

        POST /templates/{id}/apply/
        Body: {gameday_id: int, team_mapping: {}}

        Returns:
            200: {success: true, gameinfos_created: int, message: str}
            400: {error: str}
            403: the template's write right or ``gameday.edit`` is missing (C-87)
        """
        template = self.get_object()

        # Validate request data
        serializer = ApplyTemplateRequestSerializer(
            data=request.data, context={"request": request}
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        # The gameday half of the gate (C-87): the body names the gameday, so
        # it is resolved here, once, and reused by the write audit. The
        # serializer just checked it exists (400 above); get_object_or_404
        # keeps the service's own answer for a gameday deleted in between.
        gameday = get_object_or_404(
            Gameday.objects.select_related("author"),
            pk=serializer.validated_data["gameday_id"],
        )
        if not may_edit_gameday(request, gameday):
            raise PermissionDenied()

        try:
            with audited_write(request, "gameday.edit", gameday):
                result = apply_template(
                    template,
                    gameday_id=serializer.validated_data["gameday_id"],
                    team_mapping=serializer.validated_data["team_mapping"],
                    applied_by=request.user if request.user.is_authenticated else None,
                    start_time=serializer.validated_data["start_time"],
                    game_duration=serializer.validated_data["game_duration"],
                    break_duration=serializer.validated_data["break_duration"],
                    num_fields=serializer.validated_data["num_fields"],
                )
        except (ApplicationError, IntegrityError):
            # IntegrityError: template data the schema rejects (e.g. a NOT NULL
            # column); the transaction is rolled back, so report it as a bad request.
            logging.exception("Error applying schedule template")
            return Response(
                {"error": "Failed to apply template"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "success": result.success,
                "gameinfos_created": result.gameinfos_created,
                "message": result.message,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"])
    def clone(self, request, pk=None):
        """
        Clone template (with all slots and update rules).

        POST /templates/{id}/clone/

        Returns:
            201: Cloned template data
        """
        template = self.get_object()

        cloned_template = clone_template(
            template,
            new_name=request.data.get("new_name"),
            user=request.user,
        )

        serializer = ScheduleTemplateDetailSerializer(
            cloned_template, context={"request": request}
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"])
    def validate(self, request, pk=None):
        """
        Validate template consistency.

        GET /templates/{id}/validate/

        Returns:
            200: {is_valid: bool, errors: [], warnings: []}
        """
        template = self.get_object()
        return Response(validate_template(template), status=status.HTTP_200_OK)

    @action(detail=True, methods=["get"])
    def preview(self, request, pk=None):
        """
        Preview template schedule.

        GET /templates/{id}/preview/

        Returns:
            200: {slots: [...]}
        """
        template = self.get_object()
        serializer = TemplateSlotSerializer(
            preview_slots(template), many=True, context={"request": request}
        )
        return Response({"slots": serializer.data}, status=status.HTTP_200_OK)

    @action(detail=False, methods=["post"], url_path="save-from-designer")
    def save_from_designer(self, request):
        """
        Create a new ScheduleTemplate from a designer GenericTemplate payload.

        POST /templates/save-from-designer/
        Body: GenericTemplate JSON (name, num_teams, num_fields, num_groups,
              game_duration, sharing, slots[])

        Returns:
            201: {id, name, ...}
            400: {error: str}
        """
        try:
            template = save_template_from_designer(
                request.data,
                request.user,
                may_share=lambda candidate: request_may_share(request, candidate),
            )
        except TemplateActionError as exc:
            logger.exception(
                "Saving template from designer failed for user %s", request.user.pk
            )
            return Response(
                {
                    "error": _TEMPLATE_ACTION_ERRORS.get(
                        exc.reason, _TEMPLATE_ACTION_FALLBACK_ERROR
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = ScheduleTemplateDetailSerializer(
            template, context={"request": request}
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"])
    def usage(self, request, pk=None):
        """
        Get template usage statistics.

        GET /templates/{id}/usage/

        Returns:
            200: {applications_count: int, recent_applications: [...]}
        """
        template = self.get_object()

        applications_count, recent = template_usage(template)
        recent_serializer = TemplateApplicationSerializer(
            recent, many=True, context={"request": request}
        )

        return Response(
            {
                "applications_count": applications_count,
                "recent_applications": recent_serializer.data,
            },
            status=status.HTTP_200_OK,
        )


def _body(request) -> dict:
    """The JSON object of the request; a list or scalar has no fields."""
    return request.data if isinstance(request.data, dict) else {}


@extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
class TeamCreationView(APIView):
    """
    Create a single team by name.

    POST /api/designer/teams/
    Body: {"name": "Team Alpha"}

    Returns:
        201: {"id": 1, "name": "Team Alpha"} — team was created
        200: {"id": 1, "name": "Team Alpha"} — team already existed
        400: {"error": "..."} — validation error
    """

    # mock teams are a platform action of their own (R3-8)
    permission_classes = [
        legacy_message(
            CanPermission("team.create_mock", legacy=IsStaffOrReadOnly),
        )
    ]

    def post(self, request):
        name = _body(request).get("name", "")
        name = name.strip() if isinstance(name, str) else ""
        if not name:
            return Response(
                {"error": "name is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        max_length = Team._meta.get_field("name").max_length
        if len(name) > max_length:
            return Response(
                {"error": f"name must have at most {max_length} characters"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            team, created = get_or_create_placeholder_team(name, location="placeholder")
        except IntegrityError:
            return Response(
                {
                    "error": f"Could not create team '{name}': a team with similar name already exists."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        response_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response({"id": team.pk, "name": team.name}, status=response_status)


@extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.ANY)
class TeamBulkCreationView(APIView):
    """
    Create N auto-named teams.

    POST /api/designer/teams/bulk/
    Body: {"count": 6}

    Returns:
        201: [{"id": 1, "name": "Team 1"}, ...]
        400: {"error": "..."} — validation error
    """

    # mock teams are a platform action of their own (R3-8)
    permission_classes = [
        legacy_message(
            CanPermission("team.create_mock", legacy=IsStaffOrReadOnly),
        )
    ]

    def post(self, request):
        count = _body(request).get("count")
        if count is None:
            return Response(
                {"error": "count is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            count = int(count)
        except (TypeError, ValueError):
            return Response(
                {"error": "count must be an integer"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if count < 1:
            return Response(
                {"error": "count must be between 1 and 50"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if count > 50:
            return Response(
                {"error": "count must be between 1 and 50"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        teams = []
        for i in range(1, count + 1):
            name = f"Team {i}"
            try:
                team, _ = get_or_create_placeholder_team(name, location="placeholder")
            except IntegrityError:
                return Response(
                    {
                        "error": f"Could not create team '{name}': a team with similar name already exists."
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            teams.append({"id": team.pk, "name": team.name})

        return Response(teams, status=status.HTTP_201_CREATED)


@extend_schema(responses=OpenApiTypes.ANY)
class LeagueTeamsView(APIView):
    """
    GET /api/designer/gamedays/<gameday_id>/league-teams/
    Returns teams in the gameday's league+season via SeasonLeagueTeam.
    Falls back to all teams if no SeasonLeagueTeam is configured.

    Pass ?scope=all to skip the league restriction and return all teams
    regardless of SeasonLeagueTeam - used when picking teams that aren't
    part of the gameday's own league, e.g. external officials.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, gameday_id):
        from django.shortcuts import get_object_or_404

        from gamedays.models import SeasonLeagueTeam, Team

        gameday = get_object_or_404(Gameday, pk=gameday_id)
        scope_all = request.query_params.get("scope") == "all"
        slt = (
            None
            if scope_all
            else SeasonLeagueTeam.objects.filter(
                season=gameday.season, league=gameday.league
            ).first()
        )

        if slt:
            teams = slt.teams.select_related("association").all()
        else:
            teams = (
                Team.objects.exclude(location="dummy")
                .select_related("association")
                .order_by("name")
            )

        return Response(
            [
                {
                    "id": t.pk,
                    "name": t.name,
                    "association_id": t.association_id,
                    "association_abbr": t.association.abbr if t.association else None,
                    "association_name": t.association.name if t.association else None,
                }
                for t in teams
            ]
        )


@extend_schema(responses=OpenApiTypes.OBJECT)
class ConfigView(APIView):
    """The designer's start-up config for the signed-in user.

    ``permissions`` is a coarse capability hint (R3-8, C-89, D59), not the
    authority for any single write: ``template.share`` says the user holds it
    in *some* league (a league-less payload cannot decide a template - the
    per-template gate, ``TemplateWrite``/``may_share``, does), ``template.share_global``
    the global template's action, mock teams as creating one. While the areas
    are off every key is today's staff rule, so the designer renders the same
    buttons as before R6-4 dropped the ``is_staff`` key (D56). No ``is_staff``
    key: this payload is the SPA's only permission source, and the actions
    replace it (C18).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        from django.conf import settings
        from gamedays.models import UserProfile

        avatar_url = None
        try:
            profile = UserProfile.objects.get(user=request.user)
            if profile.avatar:
                avatar_url = profile.avatar.url
        except UserProfile.DoesNotExist:
            pass

        is_staff = bool(request.user and request.user.is_staff)
        # no league: the three actions are decided without one (the platform
        # switch, or a template with none), so the league header is not read
        actor = authz_actor(request)
        permissions = {
            # only a hint: held in some league, not on this template (C-89)
            "template.share": may_share_anywhere(actor, is_staff),
            # a global template is platform-wide, so a fresh one decides it
            "template.share_global": may_share(
                actor,
                request.user,
                ScheduleTemplate(sharing=ScheduleTemplate.SHARING_GLOBAL),
            ),
            "team.create_mock": decide(
                actor, "team.create_mock", legacy=lambda: is_staff
            ),
        }
        return Response(
            {
                "mock_teams": getattr(settings, "MOCK_TEAMS", False),
                "permissions": permissions,
                "username": request.user.username,
                "avatar_url": avatar_url,
            }
        )
