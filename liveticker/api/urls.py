from django.urls import path

from liveticker.api.push_views import (
    PushConfigView,
    PushSubscriptionView,
    PushUnsubscribeView,
)
from liveticker.api.views import LivetickerAPIView
from liveticker.stream.views import liveticker_stream

API_LIVETICKER_ALL = "api-liveticker"
API_LIVETICKER_STREAM = "api-liveticker-stream"
API_LIVETICKER_PUSH_CONFIG = "api-liveticker-push-config"
API_LIVETICKER_PUSH_SUBSCRIPTIONS = "api-liveticker-push-subscriptions"
API_LIVETICKER_PUSH_UNSUBSCRIBE = "api-liveticker-push-unsubscribe"

urlpatterns = [
    path("", LivetickerAPIView.as_view(), name=API_LIVETICKER_ALL),
    path("stream/", liveticker_stream, name=API_LIVETICKER_STREAM),
    # Anonymous fan push (F2): no account, the endpoint is the identity.
    path("push/config/", PushConfigView.as_view(), name=API_LIVETICKER_PUSH_CONFIG),
    path(
        "push/subscriptions/",
        PushSubscriptionView.as_view(),
        name=API_LIVETICKER_PUSH_SUBSCRIPTIONS,
    ),
    path(
        "push/subscriptions/unsubscribe/",
        PushUnsubscribeView.as_view(),
        name=API_LIVETICKER_PUSH_UNSUBSCRIBE,
    ),
]
