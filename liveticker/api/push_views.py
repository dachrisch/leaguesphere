"""Anonymous fan-push API (F2.1): config, subscribe and unsubscribe.

A fan has no account here -- the Web Push endpoint is the identity, and
knowing it is the capability to remove the subscription. The views therefore
authenticate nobody, throttle per client through DRF's scoped throttle (which
reads X-Forwarded-For using ``NUM_PROXIES``, so a forged header cannot dodge
the rate), validate strictly, and never log the endpoint or the keys.
"""

from django.conf import settings
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from liveticker.api.serializers import (
    PushConfigSerializer,
    PushSubscriptionSerializer,
    PushSubscriptionStateSerializer,
    PushUnsubscribeSerializer,
)
from liveticker.models import (
    PushSubscription,
    PushSubscriptionTeam,
    hash_endpoint,
)
from liveticker.service.push_outbox import push_enabled

THROTTLE_SCOPE = "liveticker_push"


def push_unavailable():
    """The answer of a write endpoint while the feature flag is off.

    503 matches the other feature-flagged endpoints of the project (the chat
    API): the route exists but this deployment cannot serve it, unlike a 404
    that would pretend it never existed.
    """
    return Response(
        {"detail": _("Push notifications are disabled on this deployment.")},
        status=status.HTTP_503_SERVICE_UNAVAILABLE,
    )


class PushView(APIView):
    """Shared anonymous, throttled base of the three push endpoints.

    Public contract: no authentication is read or required; the endpoint URL
    is the only identity and it is a capability (it can remove itself).
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = THROTTLE_SCOPE
    public_read = True


class PushConfigView(PushView):
    """GET /api/liveticker/push/config/ -- feature flag and VAPID public key.

    Public contract: anonymous read; the public key is only exposed when the
    feature is enabled, because it is useless without a sender, and an empty
    string keeps a client from subscribing to a deployment that would never
    deliver.
    """

    @extend_schema(responses={200: PushConfigSerializer})
    def get(self, request):
        enabled = bool(getattr(settings, "LIVETICKER_PUSH_ENABLED", False))
        return Response(
            {
                "enabled": enabled,
                "vapid_public_key": (
                    settings.LIVETICKER_VAPID_PUBLIC_KEY if enabled else ""
                ),
            }
        )


def _sync_teams(subscription, team_ids):
    """Make the followed-team rows exactly ``team_ids``.

    No read-then-write: the delete trims what is unwanted and
    ``ignore_conflicts`` absorbs a pair a concurrent request (a second tab)
    inserted between them, so the unique constraint never surfaces as a 500.
    """
    wanted = set(team_ids)
    subscription.team_links.exclude(team_id__in=wanted).delete()
    PushSubscriptionTeam.objects.bulk_create(
        [
            PushSubscriptionTeam(subscription=subscription, team_id=team_id)
            for team_id in sorted(wanted)
        ],
        ignore_conflicts=True,
    )


class PushSubscriptionView(PushView):
    """POST /api/liveticker/push/subscriptions/ -- idempotent upsert.

    Self-service of the device context: the endpoint is the caller's own
    device capability, so the request may change its own teams/preferences
    without any account. Ownership is the endpoint itself (the row is only
    reachable with the exact endpoint the browser holds). The response echoes
    the stored state but never the keys.
    """

    public_read = False
    self_service = True

    @extend_schema(
        request=PushSubscriptionSerializer,
        responses={200: PushSubscriptionStateSerializer},
    )
    def post(self, request):
        if not push_enabled():
            return push_unavailable()
        serializer = PushSubscriptionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        # A nested serializer's defaults only run when the object is present;
        # an omitted ``preferences`` means every switch stays on.
        preferences = data.get("preferences") or {
            "kickoff": True,
            "touchdown": True,
            "final": True,
        }
        subscription, _ = PushSubscription.objects.update_or_create(
            endpoint_hash=hash_endpoint(data["endpoint"]),
            defaults={
                "endpoint": data["endpoint"],
                "p256dh": data["keys"]["p256dh"],
                "auth": data["keys"]["auth"],
                "notify_kickoff": preferences["kickoff"],
                "notify_touchdown": preferences["touchdown"],
                "notify_final": preferences["final"],
            },
        )
        team_ids = data["team_ids"]
        _sync_teams(subscription, team_ids)
        return Response(
            {
                "id": str(subscription.pk),
                "team_ids": team_ids,
                "preferences": preferences,
            }
        )


class PushUnsubscribeView(PushView):
    """POST /api/liveticker/push/subscriptions/unsubscribe/ -- remove by endpoint.

    Self-service of the device context: the endpoint is the capability; the
    answer is the same 204 whether the row existed or not, so it cannot be
    used to probe endpoints.
    """

    public_read = False
    self_service = True

    @extend_schema(request=PushUnsubscribeSerializer, responses={204: None})
    def post(self, request):
        if not push_enabled():
            return push_unavailable()
        serializer = PushUnsubscribeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        PushSubscription.objects.filter(
            endpoint_hash=hash_endpoint(serializer.validated_data["endpoint"])
        ).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
