"""The site header's notification bell and its cached unread count."""

from django import template
from django.urls import reverse

from notifications.service import unread_count

register = template.Library()


@register.simple_tag(takes_context=True)
def notification_bell(context):
    request = context.get("request")
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return {"count": 0, "url": ""}
    if getattr(user, "pk", None) is None:
        # An unsaved user (template unit tests) has no notifications and must
        # not trigger a database query.
        return {"count": 0, "url": ""}
    count = getattr(user, "unread_notification_count", None)
    if count is None:
        count = unread_count(user)
    return {
        "count": count,
        "url": reverse("notifications-list"),
    }
