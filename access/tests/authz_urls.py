"""Probe routes for the request-context tests: each reports the authz context it saw."""

from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import path
from django.views import View
from knox.auth import TokenAuthentication
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.viewsets import ViewSet
from rest_framework.response import Response
from rest_framework.views import APIView

from league_manager.urls import urlpatterns as site_urlpatterns
from access.authentication import OfficialSessionAuthentication
from core.authz import active_league, current_actor
from core.authz.drf import AuthzContextMixin, CanPermission
from core.authz.views import CanRequiredMixin
from gamedays.models import Gameday


def seen():
    actor = current_actor()
    return {
        "user": actor.user_id,
        "official": actor.official_id,
        "anonymous": actor.is_anonymous,
        "league": active_league(),
    }


def probe(request, league_slug=None):
    return JsonResponse(seen())


def boom(request):
    raise RuntimeError("boom")


class ApiProbe(AuthzContextMixin, APIView):
    authentication_classes = (
        TokenAuthentication,
        SessionAuthentication,
        OfficialSessionAuthentication,
    )
    permission_classes = (AllowAny,)

    def get(self, request, league_slug=None):
        return Response(seen())

    def post(self, request, league_slug=None):
        return Response(seen())


class PlainApiProbe(AuthzContextMixin, APIView):
    """The default authentication classes: Knox, then session."""

    permission_classes = (AllowAny,)

    def post(self, request):
        return Response(seen())


class ApiBoom(AuthzContextMixin, APIView):
    permission_classes = (AllowAny,)

    def get(self, request):
        raise RuntimeError("boom")


class OwnerOnly(BasePermission):
    """A legacy rule that judges the object: only the gameday's author."""

    def has_object_permission(self, request, view, obj):
        return obj.author_id == request.user.pk


class DenyAll(BasePermission):
    def has_permission(self, request, view):
        return False


class GamedayApi(APIView):
    """Checks its gameday twice: the adapter decides once."""

    def get(self, request, pk):
        gameday = Gameday.objects.get(pk=pk)
        self.check_object_permissions(request, gameday)
        self.check_object_permissions(request, gameday)
        return Response({"ok": True})


def gameday_api(*permissions):
    return type("Api", (GamedayApi,), {"permission_classes": permissions}).as_view()


class GamedayList(ViewSet):
    """A list route: per_object must not let it pass unchecked."""

    permission_classes = (
        CanPermission("gameday.edit", per_object=True, legacy=IsAuthenticated),
    )

    def list(self, request):
        return Response([])


class GamedayCollection(ViewSet):
    """A custom collection action (detail=False): no object check ever runs."""

    permission_classes = (
        CanPermission("gameday.edit", per_object=True, legacy=DenyAll),
    )

    def recent(self, request):
        return Response([])


class GamedayDetail(ViewSet):
    """A custom detail action (detail=True) that reaches its object."""

    permission_classes = (
        CanPermission("gameday.edit", per_object=True, legacy=DenyAll),
    )

    def publish(self, request, pk):
        self.check_object_permissions(request, Gameday.objects.get(pk=pk))
        return Response([])


class CreateApi(AuthzContextMixin, APIView):
    permission_classes = (CanPermission("gameday.create"),)

    def get(self, request):
        return Response({"ok": True})


class EditPage(CanRequiredMixin, View):
    can_action = "gameday.edit"

    def get_can_object(self):
        return Gameday.objects.get(pk=self.kwargs["pk"])

    def get(self, request, pk):
        return HttpResponse("ok")


class EditPage404(EditPage):
    """The common idiom: get_object_or_404, and a pk that may be malformed."""

    def get_can_object(self):
        return get_object_or_404(Gameday, pk=self.kwargs["pk"])


class CreatePage(CanRequiredMixin, View):
    can_action = "gameday.create"

    def legacy_check(self):
        return self.request.user.is_staff

    def get(self, request):
        return HttpResponse("ok")


urlpatterns = [
    path(
        "api/gamedays/<int:pk>/edit/",
        gameday_api(CanPermission("gameday.edit", per_object=True)),
    ),
    path(
        "api/gamedays/<int:pk>/read/",
        gameday_api(CanPermission("gameday.read", per_object=True)),
    ),
    path(
        "api/gamedays/<int:pk>/legacy/",
        gameday_api(CanPermission("gameday.edit", per_object=True, legacy=DenyAll)),
    ),
    path(
        "api/gamedays/<int:pk>/owner/",
        gameday_api(CanPermission("gameday.edit", legacy=AllowAny & OwnerOnly)),
    ),
    path(
        "api/gamedays/<int:pk>/plain/",
        gameday_api(CanPermission("gameday.edit", legacy=AllowAny)),
    ),
    path(
        "api/gamedays/<int:pk>/kernel/",
        gameday_api(CanPermission("gameday.edit")),
    ),
    path(
        "api/gamedays/<int:pk>/authenticated/",
        gameday_api(
            CanPermission("gameday.edit", per_object=True, legacy=IsAuthenticated)
        ),
    ),
    path("api/gamedays/", GamedayList.as_view({"get": "list"})),
    path(
        "api/gamedays/recent/",
        GamedayCollection.as_view({"get": "recent"}, detail=False),
    ),
    # wired by hand without detail=: DRF leaves view.detail None
    path("api/gamedays/recent-bare/", GamedayCollection.as_view({"get": "recent"})),
    path(
        "api/gamedays/<int:pk>/publish/",
        GamedayDetail.as_view({"get": "publish"}, detail=True),
    ),
    path("api/gamedays/new/", CreateApi.as_view()),
    path("pages/gamedays/<int:pk>/edit/", EditPage.as_view()),
    path("pages/gamedays/<str:pk>/edit-404/", EditPage404.as_view()),
    path("pages/gamedays/new/", CreatePage.as_view()),
    path("probe/", probe),
    path("leagues/<slug:league_slug>/probe/", probe),
    path("boom/", boom),
    path("api/probe/", ApiProbe.as_view()),
    path("api/leagues/<slug:league_slug>/probe/", ApiProbe.as_view()),
    path("api/plain/", PlainApiProbe.as_view()),
    path("api/boom/", ApiBoom.as_view()),
    # the site's routes, so error pages can reverse their links
    *site_urlpatterns,
]
