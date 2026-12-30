from django.urls import path

from notifications.views import (
    MarkAllReadView,
    NotificationListView,
    NotificationOpenView,
    NotificationSettingsView,
)

urlpatterns = [
    path("", NotificationListView.as_view(), name="notifications-list"),
    path(
        "mark-all-read/",
        MarkAllReadView.as_view(),
        name="notifications-mark-all-read",
    ),
    path(
        "settings/", NotificationSettingsView.as_view(), name="notifications-settings"
    ),
    path("<int:pk>/open/", NotificationOpenView.as_view(), name="notifications-open"),
]
