"""Domain-facing notification service: ``notify()`` and ``resolve()`` (D1, D9).

``notify()`` only writes rows, inside the caller's transaction; it never sends
mail. The notifications worker later delivers ``EmailDelivery`` rows through
Django's ``EMAIL_BACKEND``. ``resolve(subject)`` clears a notification about an
open task for everybody once that task is decided, withdrawn or expires.
"""

from __future__ import annotations

from typing import Iterable, List

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from notifications import catalog
from notifications.models import EmailDelivery, EmailPreference, Notification

UNREAD_COUNT_TTL = 60


def _cache_key(user_id: int) -> str:
    return f"notifications-unread-count:{user_id}"


def unread_count(user) -> int:
    """The user's unread count, cached per process for ``UNREAD_COUNT_TTL``.

    A user loaded through the auth backend already carries the count as
    ``unread_notification_count`` (one subquery on the user row); use it
    instead of issuing a second query.
    """
    if user is None or not getattr(user, "is_authenticated", False):
        return 0
    annotated = getattr(user, "unread_notification_count", None)
    if annotated is not None:
        return annotated
    key = _cache_key(user.pk)
    count = cache.get(key)
    if count is None:
        count = Notification.objects.filter(
            user_id=user.pk, read_at__isnull=True
        ).count()
        cache.set(key, count, UNREAD_COUNT_TTL)
    return count


def invalidate_unread_count(user_id: int) -> None:
    cache.delete(_cache_key(user_id))


def _preferences(user_ids: Iterable[int], category: str) -> dict:
    user_ids = list(user_ids)
    if not user_ids:
        return {}
    return dict(
        EmailPreference.objects.filter(
            user_id__in=user_ids, category=category
        ).values_list("user_id", "enabled")
    )


def effective_email(kind: catalog.Kind, user, preferences: dict) -> bool:
    """Does ``user`` get email for ``kind``?

    The kind's default, overridden by the user's category choice (D4), and
    requiring an address on the account.
    """
    if user.pk in preferences:
        enabled = bool(preferences[user.pk])
    else:
        enabled = kind.email
    return bool(enabled and (getattr(user, "email", "") or "").strip())


def _delivery_status() -> str:
    if getattr(settings, "NOTIFICATIONS_EMAIL_ENABLED", False):
        return EmailDelivery.PENDING
    return EmailDelivery.RECORDED


def _clean_emails(emails: Iterable[str]) -> List[str]:
    seen = set()
    cleaned = []
    for address in emails or ():
        value = (address or "").strip()
        key = value.lower()
        if not value or key in seen:
            continue
        seen.add(key)
        cleaned.append(value)
    return cleaned


def notify(
    kind: str,
    *,
    users: Iterable = (),
    emails: Iterable[str] = (),
    params=None,
    url: str = "",
    subject: str = "",
    actor=None,
) -> List[Notification]:
    """Write in-app notifications and queued email deliveries.

    Raises ``UnknownKind`` or ``InvalidParams`` for a catalog mistake. The
    triggering user is never notified about their own action. Nothing is sent
    here; a failing email can never fail the triggering action.
    """
    definition = catalog.get_kind(kind)
    params = catalog.validate_params(definition, params or {})

    actor_id = getattr(actor, "pk", None)
    unique_users = {}
    for user in users or ():
        if user is None or getattr(user, "pk", None) is None:
            continue
        if actor_id is not None and user.pk == actor_id:
            continue
        unique_users[user.pk] = user
    user_list = [unique_users[pk] for pk in sorted(unique_users)]

    explicit_emails = _clean_emails(emails)
    preferences = _preferences([u.pk for u in user_list], definition.category)
    status = _delivery_status()
    now = timezone.now()
    created: List[Notification] = []
    queued_addresses = set()

    for user in user_list:
        notification = Notification.objects.create(
            user=user,
            kind=kind,
            params=params,
            url=url,
            subject=subject[:200],
            actor=actor if actor_id is not None else None,
        )
        created.append(notification)
        if effective_email(definition, user, preferences):
            address = user.email.strip()
            queued_addresses.add(address.lower())
            EmailDelivery.objects.create(
                notification=notification,
                recipient_email=address,
                kind=kind,
                params=params,
                url=url,
                subject=subject[:200],
                status=status,
                available_at=now,
            )
        invalidate_unread_count(user.pk)

    for address in explicit_emails:
        if address.lower() in queued_addresses:
            continue
        queued_addresses.add(address.lower())
        EmailDelivery.objects.create(
            notification=None,
            recipient_email=address,
            kind=kind,
            params=params,
            url=url,
            subject=subject[:200],
            status=status,
            available_at=now,
        )

    return created


def resolve(subject: str):
    """Clear a task's open notifications for everybody (D9).

    Unread in-app rows for ``subject`` become read, and their pending email
    deliveries are skipped so nobody gets mailed about finished work.
    """
    if not subject:
        return 0, 0
    now = timezone.now()
    user_ids = list(
        Notification.objects.filter(subject=subject, read_at__isnull=True).values_list(
            "user_id", flat=True
        )
    )
    read = Notification.objects.filter(subject=subject, read_at__isnull=True).update(
        read_at=now
    )
    skipped = EmailDelivery.objects.filter(
        subject=subject, status=EmailDelivery.PENDING
    ).update(status=EmailDelivery.SKIPPED)
    for user_id in set(user_ids):
        invalidate_unread_count(user_id)
    return read, skipped
