"""Render notifications from ``kind + params`` (never stored translated text).

In-app texts are rendered when the page is viewed, in the viewer's active
language. Emails are German for now: the language only lives in a cookie
(ADR 0032) which the worker cannot see, so the worker renders inside
``translation.override("de")``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import translation
from django.utils.translation import gettext

from core.url_service import UrlService
from notifications import catalog


@dataclass(frozen=True)
class Rendered:
    title: str
    body: str


def render(kind: str, params: Dict[str, Any]) -> Rendered:
    definition = catalog.get_kind(kind)
    params = catalog.validate_params(definition, params or {})
    return Rendered(
        title=str(definition.title) % params,
        body=str(definition.body) % params,
    )


def build_email(delivery) -> EmailMultiAlternatives:
    """Build the message for one ``EmailDelivery`` (German, shared template)."""
    with translation.override("de"):
        rendered = render(delivery.kind, delivery.params)
        if delivery.notification_id:
            action_url = UrlService.build_absolute_url(
                "notifications-open", {"pk": delivery.notification_id}
            )
            settings_url = UrlService.build_absolute_url("notifications-settings")
        else:
            action_url = UrlService.absolute(delivery.url)
            settings_url = ""
        context = {
            "title": rendered.title,
            "body": rendered.body,
            "action_url": action_url,
            "action_label": gettext("notifications.email.action"),
            "settings_url": settings_url,
            "settings_label": gettext("notifications.email.settings"),
            "reason": gettext("notifications.email.reason"),
        }
        text_body = render_to_string("notifications/email/base.txt", context)
        html_body = render_to_string("notifications/email/base.html", context)
    message = EmailMultiAlternatives(
        subject=rendered.title,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[delivery.recipient_email],
        reply_to=(
            [settings.NOTIFICATIONS_REPLY_TO]
            if getattr(settings, "NOTIFICATIONS_REPLY_TO", "")
            else None
        ),
    )
    message.attach_alternative(html_body, "text/html")
    return message
