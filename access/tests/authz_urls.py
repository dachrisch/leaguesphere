"""Probe routes for the request-context tests: each reports the authz context it saw."""

from django.http import JsonResponse
from django.urls import path
from knox.auth import TokenAuthentication
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from league_manager.urls import urlpatterns as site_urlpatterns
from access.authentication import OfficialSessionAuthentication
from core.authz import active_league, current_actor
from core.authz.drf import AuthzContextMixin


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


urlpatterns = [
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
