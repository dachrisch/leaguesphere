"""The notifications email worker (D6).

A separate process from the web app: claim due ``EmailDelivery`` rows under a
row lock, render and send through Django's ``EMAIL_BACKEND``, retry with
backoff up to a cap, fail permanent errors at once, and prune old rows. While
``NOTIFICATIONS_EMAIL_ENABLED`` is off, pending rows are only recorded.
"""

from __future__ import annotations

import logging
import smtplib
import time
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Min, Q
from django.utils import timezone

from notifications.models import EmailDelivery, Notification
from notifications.rendering import build_email

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
BACKOFF_BASE_SECONDS = 60
BACKOFF_MAX_SECONDS = 3600
MIN_STALE_LOCK_SECONDS = 300
STALE_LOCK_MARGIN_SECONDS = 60
MAX_AGE = timedelta(days=3)
READ_RETENTION_DAYS = 180
ALL_RETENTION_DAYS = 365
DELIVERY_RETENTION_DAYS = 90


@dataclass
class BatchStats:
    claimed: int = 0
    sent: int = 0
    failed: int = 0
    retried: int = 0
    skipped: int = 0
    recorded: int = 0
    pruned: int = 0

    def summary(self) -> str:
        return (
            f"claimed={self.claimed} sent={self.sent} failed={self.failed} "
            f"retried={self.retried} skipped={self.skipped} "
            f"recorded={self.recorded} pruned={self.pruned}"
        )


def stale_lock_seconds(claim_size: int | None = None) -> int:
    size = claim_size or settings.NOTIFICATIONS_EMAIL_BATCH_SIZE
    timeout = getattr(settings, "EMAIL_TIMEOUT", 10) or 10
    return max(
        MIN_STALE_LOCK_SECONDS,
        size * (timeout + 5) + STALE_LOCK_MARGIN_SECONDS,
    )


def claim_due(limit: int, now=None):
    now = now or timezone.now()
    stale = now - timedelta(seconds=stale_lock_seconds(limit))
    with transaction.atomic():
        ids = list(
            EmailDelivery.objects.select_for_update()
            .filter(status=EmailDelivery.PENDING, available_at__lte=now)
            .filter(Q(locked_at__isnull=True) | Q(locked_at__lt=stale))
            .order_by("available_at", "pk")
            .values_list("pk", flat=True)[:limit]
        )
        if ids:
            EmailDelivery.objects.filter(pk__in=ids).update(locked_at=now)
    if not ids:
        return []
    return list(EmailDelivery.objects.filter(pk__in=ids).order_by("available_at", "pk"))


def _is_permanent(error: Exception) -> bool:
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        codes = [code for code, _message in error.recipients.values()]
        return bool(codes) and all(500 <= code < 600 for code in codes)
    if isinstance(error, smtplib.SMTPResponseException):
        return 500 <= getattr(error, "smtp_code", 0) < 600
    if isinstance(error, (smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected)):
        return False
    if isinstance(error, (smtplib.SMTPException, OSError, TimeoutError)):
        return False
    # A rendering/catalog error will not fix itself on retry.
    return True


def _error_text(error: Exception) -> str:
    return f"{type(error).__name__}: {error}"[:500]


def _mark_sent(row, now, attempts) -> None:
    EmailDelivery.objects.filter(pk=row.pk).update(
        status=EmailDelivery.SENT,
        attempts=attempts,
        sent_at=now,
        locked_at=None,
        last_error="",
    )


def _mark_failed(row, now, attempts, reason) -> None:
    EmailDelivery.objects.filter(pk=row.pk).update(
        status=EmailDelivery.FAILED,
        attempts=attempts,
        locked_at=None,
        last_error=reason[:500],
    )


def _retry(row, now, attempts, reason) -> bool:
    if attempts >= MAX_ATTEMPTS:
        _mark_failed(row, now, attempts, reason)
        return False
    delay = min(BACKOFF_BASE_SECONDS * (2 ** (attempts - 1)), BACKOFF_MAX_SECONDS)
    EmailDelivery.objects.filter(pk=row.pk).update(
        status=EmailDelivery.PENDING,
        attempts=attempts,
        available_at=now + timedelta(seconds=delay),
        locked_at=None,
        last_error=reason[:500],
    )
    return True


def deliver(row, now=None, stats: BatchStats | None = None) -> str:
    now = now or timezone.now()
    attempts = row.attempts + 1
    if now - row.created_at > MAX_AGE:
        _mark_failed(row, now, attempts, "too old to send")
        return "failed"
    try:
        message = build_email(row)
        message.send(fail_silently=False)
    except Exception as error:  # one bad row must never kill the worker
        reason = _error_text(error)
        if _is_permanent(error):
            _mark_failed(row, now, attempts, reason)
            logger.warning(
                "notification email failed permanently row=%s kind=%s error=%s",
                row.pk,
                row.kind,
                type(error).__name__,
            )
            return "failed"
        if _retry(row, now, attempts, reason):
            logger.info(
                "notification email retry row=%s kind=%s attempt=%s error=%s",
                row.pk,
                row.kind,
                attempts,
                type(error).__name__,
            )
            return "retried"
        logger.warning(
            "notification email failed row=%s kind=%s attempts=%s error=%s",
            row.pk,
            row.kind,
            attempts,
            type(error).__name__,
        )
        return "failed"
    _mark_sent(row, now, attempts)
    return "sent"


def prune(now=None) -> int:
    now = now or timezone.now()
    read_cutoff = now - timedelta(days=READ_RETENTION_DAYS)
    all_cutoff = now - timedelta(days=ALL_RETENTION_DAYS)
    delivery_cutoff = now - timedelta(days=DELIVERY_RETENTION_DAYS)
    read_deleted, _ = Notification.objects.filter(
        read_at__isnull=False, created_at__lt=read_cutoff
    ).delete()
    all_deleted, _ = Notification.objects.filter(created_at__lt=all_cutoff).delete()
    delivery_deleted, _ = (
        EmailDelivery.objects.filter(created_at__lt=delivery_cutoff)
        .exclude(status=EmailDelivery.PENDING)
        .delete()
    )
    return read_deleted + all_deleted + delivery_deleted


def status_snapshot(now=None) -> dict:
    now = now or timezone.now()
    pending = EmailDelivery.objects.filter(status=EmailDelivery.PENDING)
    return {
        "pending": pending.count(),
        "due": pending.filter(available_at__lte=now).count(),
        "enabled": bool(getattr(settings, "NOTIFICATIONS_EMAIL_ENABLED", False)),
    }


def delivery_report(now=None) -> dict:
    """Operational snapshot of the email queue in one aggregate query."""
    now = now or timezone.now()
    stale_before = now - timedelta(seconds=stale_lock_seconds())
    counts = EmailDelivery.objects.aggregate(
        pending=Count("pk", filter=Q(status=EmailDelivery.PENDING)),
        due=Count(
            "pk",
            filter=Q(status=EmailDelivery.PENDING, available_at__lte=now),
        ),
        stuck=Count(
            "pk",
            filter=Q(
                status=EmailDelivery.PENDING,
                locked_at__isnull=False,
                locked_at__lt=stale_before,
            ),
        ),
        failed=Count("pk", filter=Q(status=EmailDelivery.FAILED)),
        sent=Count("pk", filter=Q(status=EmailDelivery.SENT)),
        skipped=Count("pk", filter=Q(status=EmailDelivery.SKIPPED)),
        recorded=Count("pk", filter=Q(status=EmailDelivery.RECORDED)),
        oldest_pending_at=Min("created_at", filter=Q(status=EmailDelivery.PENDING)),
    )
    oldest = counts.pop("oldest_pending_at")
    counts["oldest_pending_age_seconds"] = (
        int((now - oldest).total_seconds()) if oldest is not None else None
    )
    counts["enabled"] = bool(getattr(settings, "NOTIFICATIONS_EMAIL_ENABLED", False))
    return counts


def run_once(limit: int | None = None, now=None) -> BatchStats:
    stats = BatchStats()
    now = now or timezone.now()
    if not getattr(settings, "NOTIFICATIONS_EMAIL_ENABLED", False):
        stats.recorded = EmailDelivery.objects.filter(
            status=EmailDelivery.PENDING
        ).update(status=EmailDelivery.RECORDED, locked_at=None)
        stats.pruned = prune(now)
        return stats

    rows = claim_due(limit or settings.NOTIFICATIONS_EMAIL_BATCH_SIZE, now)
    stats.claimed = len(rows)
    for row in rows:
        outcome = deliver(row, now=now, stats=stats)
        if outcome == "sent":
            stats.sent += 1
        elif outcome == "retried":
            stats.retried += 1
        elif outcome == "skipped":
            stats.skipped += 1
        else:
            stats.failed += 1
    stats.pruned = prune(now)
    logger.info("notification email batch: %s", stats.summary())
    return stats


def run_forever(
    max_batches: int | None = None, limit: int | None = None, sleep=time.sleep
):
    batches = 0
    while max_batches is None or batches < max_batches:
        run_once(limit=limit)
        batches += 1
        if max_batches is None or batches < max_batches:
            sleep(settings.NOTIFICATIONS_EMAIL_POLL_SECONDS)
