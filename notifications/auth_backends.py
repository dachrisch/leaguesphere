"""Session user loading with the notification unread count attached.

The header bell shows one unread number on every signed-in page. Counting it
in a second query would charge every page for it; instead the count travels
with the user row the authentication middleware already loads, as one
correlated subquery on the indexed ``(user, read_at)`` pair.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Count, IntegerField, OuterRef, Subquery
from django.db.models.functions import Coalesce


def annotate_unread_count(queryset):
    """Annotate a ``User`` queryset with its unread notification count."""
    from notifications.models import Notification

    unread = (
        Notification.objects.filter(user_id=OuterRef("pk"), read_at__isnull=True)
        .values("user_id")
        .annotate(total=Count("pk"))
        .values("total")
    )
    return queryset.annotate(
        unread_notification_count=Coalesce(
            Subquery(unread, output_field=IntegerField()), 0
        )
    )


class NotificationsBackend(ModelBackend):
    """The project's one auth backend; adds the unread count to ``get_user``."""

    def get_user(self, user_id):
        UserModel = get_user_model()
        user = (
            annotate_unread_count(UserModel._default_manager).filter(pk=user_id).first()
        )
        return user if user is not None and self.user_can_authenticate(user) else None
