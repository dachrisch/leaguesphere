"""The fan Web Push sender: claim outbox rows, send, retry, clean up (F2.5).

A separate process from the web app and from the SSE broadcaster: a slow or
dead push service must never delay a live score. One batch is short:

1. claim due pending rows under a row lock (``locked_at`` marks the claim),
2. per row, resolve the followers and the current game state *now* (a
   touchdown waited 45 s, a fan may have changed teams, a bracket slot may
   have resolved),
3. send with a timeout, mark sent / retry with backoff / dead after the last
   attempt, delete a subscription the push service reports gone (404/410),
4. prune old outbox rows.

The endpoint and the keys are the device's capability: they are never logged,
and ``last_error`` carries only the reason, never the URL.
"""

from __future__ import annotations

import json
import logging
import time
from functools import lru_cache
from dataclasses import dataclass
from datetime import datetime, time as wall_time, timedelta

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db import transaction
from django.db.models import F
from django.db.models import Q
from django.utils import timezone
from pywebpush import WebPushException, webpush
import requests

from core.url_service import UrlService
from gameevents.service.vocabulary import TOUCHDOWN
from gamedays.models import Gameday, Gameinfo, Gameresult, TeamLog
from gamedays.service.fan_display import resolve_fan_displays
from liveticker.constants import LIVETICKER_V2_GAME, LIVETICKER_V2_GAMEDAY
from liveticker.models import PushOutbox, PushSubscription
from liveticker.service.push_endpoint import validate_push_endpoint
from liveticker.service.push_payloads import milestone_payload, notice_payload

logger = logging.getLogger(__name__)

#: Attempts after which a row is dead (the plan's max 5).
MAX_ATTEMPTS = 5
#: Seconds before a retry; doubled per attempt, capped.
BACKOFF_BASE_SECONDS = 60
BACKOFF_MAX_SECONDS = 3600
#: A claim older than this is considered abandoned (worker crash) and may be
#: claimed again. It must exceed the worst case of one batch -- every claimed
#: row timing out at the HTTP timeout -- or a second worker would re-claim rows
#: a live worker is still sending and notify twice.
MIN_STALE_LOCK_SECONDS = 300
STALE_LOCK_MARGIN_SECONDS = 60
#: Sent/dead outbox rows older than this are pruned.
RETENTION_DAYS = 180
#: A match alert that could not be sent within this window is dead: the game
#: moved on, and a late kickoff/touchdown/final push only confuses. It also
#: drains a backlog that piled up while the worker (or the whole feature) was
#: off, instead of firing it all at once when push is turned on.
STALE_AFTER = timedelta(minutes=30)
#: A gameday notice belongs to its gameday, not to a game moment, so it gets
#: a longer window: until 06:00 the day after the gameday date (a gameday can
#: run past midnight). After that a late cancellation only confuses.
NOTICE_VALID_UNTIL = wall_time(hour=6)
#: HTTP timeout of one push send, in seconds.
SEND_TIMEOUT_SECONDS = 10

PREFERENCE_BY_KIND = {
    PushOutbox.KIND_KICKOFF: "notify_kickoff",
    PushOutbox.KIND_TOUCHDOWN: "notify_touchdown",
    PushOutbox.KIND_FINAL: "notify_final",
}

#: Statuses a push service uses when the subscription is gone for good.
GONE_STATUSES = (404, 410)
#: Statuses that are permanent for one subscription but not proof that it is
#: gone: 400 is a bad payload/keys, 401/403 usually a VAPID mismatch. They are
#: counted and the subscription is dropped after this many in a row; a success
#: resets the counter. A deployment-wide key error would eventually drop the
#: subscriptions it can never authenticate anyway.
PERMANENT_STATUSES = (400, 401, 403)
MAX_PERMANENT_FAILURES = 5


@dataclass
class BatchStats:
    claimed: int = 0
    sent: int = 0
    skipped: int = 0
    retried: int = 0
    dead: int = 0
    removed_subscriptions: int = 0
    pruned: int = 0

    def summary(self) -> str:
        return (
            f"claimed={self.claimed} sent={self.sent} skipped={self.skipped} "
            f"retried={self.retried} dead={self.dead} "
            f"removed_subscriptions={self.removed_subscriptions} "
            f"pruned={self.pruned}"
        )


def ensure_vapid_keys() -> None:
    """Fail fast: an enabled sender without keys can only fail per send."""
    if not settings.LIVETICKER_VAPID_PUBLIC_KEY or not (
        settings.LIVETICKER_VAPID_PRIVATE_KEY
    ):
        raise ImproperlyConfigured(
            "LIVETICKER_PUSH_ENABLED is on but the VAPID key pair is not set."
        )


def stale_lock_seconds(claim_size: int | None = None) -> int:
    """Claim age after which a row is considered abandoned, not in flight.

    ``claim_size`` is the actual batch of the claim (``--limit`` can exceed
    the setting); without it the configured batch size is the bound.
    """
    size = claim_size or settings.LIVETICKER_PUSH_BATCH_SIZE
    worst_case_batch = size * (SEND_TIMEOUT_SECONDS + 5)
    return max(MIN_STALE_LOCK_SECONDS, worst_case_batch + STALE_LOCK_MARGIN_SECONDS)


def claim_due(limit: int, now=None) -> list[PushOutbox]:
    """Claim up to ``limit`` due rows in one short transaction.

    The row lock serialises two workers, and the ``locked_at`` filter keeps
    the second one from re-claiming what the first already took: a locking
    read sees the committed claim.
    """
    now = now or timezone.now()
    stale = now - timedelta(seconds=stale_lock_seconds(limit))
    with transaction.atomic():
        ids = list(
            PushOutbox.objects.select_for_update()
            .filter(status=PushOutbox.STATUS_PENDING, available_at__lte=now)
            .filter(Q(locked_at__isnull=True) | Q(locked_at__lt=stale))
            .order_by("available_at", "pk")
            .values_list("pk", flat=True)[:limit]
        )
        if ids:
            PushOutbox.objects.filter(pk__in=ids).update(locked_at=now)
    if not ids:
        return []
    return list(
        PushOutbox.objects.filter(pk__in=ids)
        .select_related("game", "gameday", "gameday__notice")
        .order_by("available_at", "pk")
    )


def touchdown_is_live(row: PushOutbox) -> bool:
    """The TD row still exists and is not undone (undo only flags isDeleted)."""
    try:
        sequence = int(row.ref)
    except (TypeError, ValueError):
        return False
    return TeamLog.objects.filter(
        gameinfo_id=row.game_id,
        sequence=sequence,
        event=TOUCHDOWN,
        isDeleted=False,
    ).exists()


def game_is_final(row: PushOutbox) -> bool:
    """The game already got its final push: a held TD must not follow it.

    The touchdown row waits out the undo window; the final milestone is
    enqueued immediately. Fans would otherwise read "Endstand" and then
    "Touchdown". ``claim_due`` selects the game, so this adds no query.
    """
    game = row.game
    if game is None:
        return True
    return game.gameFinished is not None or game.status == Gameinfo.STATUS_COMPLETED


def subscriptions_for(row: PushOutbox):
    """The subscriptions that should get this row, resolved at send time.

    A notice is not one of the three match moments, so the Anstoß/Touchdown/
    Endstand switches do not apply in v1: it reaches every follower of a team
    playing on that gameday. A dedicated switch would need a new subscription
    column, which is out of F5's scope.
    """
    if row.kind == PushOutbox.KIND_NOTICE:
        team_ids = Gameresult.objects.filter(
            gameinfo__gameday_id=row.gameday_id
        ).values("team_id")
        return PushSubscription.objects.filter(
            team_links__team_id__in=team_ids
        ).distinct()
    if row.game_id is None:
        return PushSubscription.objects.none()
    team_ids = Gameresult.objects.filter(gameinfo_id=row.game_id).values("team_id")
    queryset = PushSubscription.objects.filter(team_links__team_id__in=team_ids)
    preference = PREFERENCE_BY_KIND.get(row.kind)
    if preference is not None:
        queryset = queryset.filter(**{preference: True})
    return queryset.distinct()


def notice_is_current(row: PushOutbox) -> bool:
    """The row still describes the gameday's active, public notice."""
    if row.gameday is None or row.gameday.status == Gameday.STATUS_DRAFT:
        return False
    notice = getattr(row.gameday, "notice", None)
    return (
        notice is not None and bool(notice.message) and notice.content_ref() == row.ref
    )


def _score(result) -> int:
    if result is None:
        return 0
    return (result.fh or 0) + (result.sh or 0)


def notice_deadline(gameday):
    """The instant after which a gameday notice is no longer worth sending."""
    naive = datetime.combine(gameday.date + timedelta(days=1), NOTICE_VALID_UNTIL)
    return timezone.make_aware(naive, timezone.get_current_timezone())


def too_old(row: PushOutbox, now) -> bool:
    """True when the row waited too long: dropping it beats a late alert.

    A gameday notice (F5) has no game and is judged by its gameday date; any
    other row by how long it has been due.
    """
    if row.game_id is None and row.gameday_id is not None:
        return now > notice_deadline(row.gameday)
    return now - row.available_at > STALE_AFTER


def payload_for(row: PushOutbox) -> dict:
    """Title/body from the current state, not from the enqueue time."""
    if row.kind == PushOutbox.KIND_NOTICE:
        notice = row.notice_payload or {}
        return notice_payload(
            notice.get("kind", ""),
            notice.get("message", ""),
            row.gameday.name if row.gameday else "",
            UrlService.build_absolute_url(
                LIVETICKER_V2_GAMEDAY, {"gameday_id": row.gameday_id}
            ),
        )
    results = list(
        Gameresult.objects.filter(gameinfo_id=row.game_id).select_related(
            "team", "team__club"
        )
    )
    home = next((r for r in results if r.isHome), None)
    away = next((r for r in results if not r.isHome), None)
    teams = [r.team for r in (home, away) if r is not None and r.team is not None]
    displays = resolve_fan_displays(teams)
    home_name = (
        displays[home.team_id].full_name
        if home is not None and home.team_id in displays
        else "TBD"
    )
    away_name = (
        displays[away.team_id].full_name
        if away is not None and away.team_id in displays
        else "TBD"
    )
    return milestone_payload(
        row.kind,
        home_name,
        away_name,
        _score(home),
        _score(away),
        row.gameday.name if row.gameday else "",
        UrlService.build_absolute_url(
            LIVETICKER_V2_GAME,
            {"gameday_id": row.gameday_id, "game_id": row.game_id},
        ),
    )


@lru_cache(maxsize=1)
def _push_session() -> requests.Session:
    """A requests session that refuses redirects.

    A push service answering 3xx must not lure the worker to another host with
    the device's capability. ``max_redirects = 0`` makes requests raise
    ``TooManyRedirects`` instead of following -- a ``RequestException`` and so
    an ``OSError``, which ``deliver`` treats as a transient failure.
    """
    session = requests.Session()
    session.max_redirects = 0
    return session


def send(subscription: PushSubscription, payload: dict) -> None:
    """One Web Push call with a timeout; raises on any non-success.

    The endpoint allowlist is enforced again here: a stored row may predate
    it or come from a direct DB write, and the endpoint decides where the
    device's key is sent.
    """
    validate_push_endpoint(subscription.endpoint)
    webpush(
        subscription_info={
            "endpoint": subscription.endpoint,
            "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
        },
        data=json.dumps(payload),
        vapid_private_key=settings.LIVETICKER_VAPID_PRIVATE_KEY,
        vapid_claims={"sub": settings.LIVETICKER_VAPID_SUBJECT},
        timeout=SEND_TIMEOUT_SECONDS,
        requests_session=_push_session(),
    )


def _mark_sent(row: PushOutbox, now) -> None:
    PushOutbox.objects.filter(pk=row.pk).update(
        status=PushOutbox.STATUS_SENT, sent_at=now, locked_at=None, last_error=""
    )


def _mark_dead(row: PushOutbox, now, reason: str) -> None:
    PushOutbox.objects.filter(pk=row.pk).update(
        status=PushOutbox.STATUS_DEAD,
        locked_at=None,
        last_error=reason[:500],
    )


def _retry(row: PushOutbox, now, reason: str) -> bool:
    """Back off and keep the row pending; ``False`` when it went dead."""
    attempts = row.attempts + 1
    if attempts >= MAX_ATTEMPTS:
        _mark_dead(row, now, reason)
        return False
    delay = min(BACKOFF_BASE_SECONDS * (2**row.attempts), BACKOFF_MAX_SECONDS)
    PushOutbox.objects.filter(pk=row.pk).update(
        attempts=attempts,
        available_at=now + timedelta(seconds=delay),
        locked_at=None,
        last_error=reason[:500],
    )
    return True


def deliver(row: PushOutbox, now=None, stats: BatchStats | None = None) -> str:
    """Send one claimed row; returns ``sent``, ``skipped``, ``retried`` or ``dead``."""
    now = now or timezone.now()
    stats = stats if stats is not None else BatchStats()
    if too_old(row, now):
        # The moment passed while the row waited (flag off, worker outage):
        # never send it late, just retire it.
        _mark_dead(row, now, "too old to send")
        return "dead"
    if row.kind == PushOutbox.KIND_TOUCHDOWN:
        if not touchdown_is_live(row):
            _mark_dead(row, now, "touchdown was undone or corrected")
            return "skipped"
        if game_is_final(row):
            _mark_dead(row, now, "the game is already final")
            return "skipped"
    if row.kind == PushOutbox.KIND_NOTICE and not notice_is_current(row):
        # Changed or cleared before the send: never deliver a stale notice.
        _mark_dead(row, now, "notice was changed or cleared")
        return "skipped"

    subscriptions = list(subscriptions_for(row))
    if not subscriptions:
        _mark_sent(row, now)
        return "skipped"

    payload = payload_for(row)
    sent = 0
    transient = 0
    for subscription in subscriptions:
        try:
            send(subscription, payload)
            sent += 1
            if subscription.consecutive_failures:
                # A success proves the subscription works again; setting 0 (not
                # a read-modify-write) cannot lose a concurrent increment.
                PushSubscription.objects.filter(pk=subscription.pk).update(
                    consecutive_failures=0
                )
        except ValidationError:
            # An endpoint outside the allowlist can never be sent to; the
            # permanent-failure counter eventually drops it (same as 400/401/403).
            _count_permanent_failure(subscription, stats)
        except WebPushException as error:
            status = error.status_code
            if status in GONE_STATUSES:
                subscription.delete()
                stats.removed_subscriptions += 1
            elif status in PERMANENT_STATUSES:
                _count_permanent_failure(subscription, stats)
            else:
                # 429/5xx/no response: worth retrying the row.
                transient += 1
        except OSError:
            # requests timeouts/connection errors are OSError subclasses.
            transient += 1

    if transient and not sent:
        return "retried" if _retry(row, now, "temporary push failure") else "dead"
    # A partial failure is not retried: a retry would re-notify the devices
    # that already got the message.
    _mark_sent(row, now)
    return "sent"


def _count_permanent_failure(subscription, stats: BatchStats) -> None:
    """Count a permanent rejection and drop the subscription at the threshold.

    A rejection is a 400/401/403 or an endpoint outside the push allowlist.

    The increment is an atomic ``F()`` update, so two outbox rows of the same
    subscription processed by concurrent workers cannot lose one. The delete
    re-reads the counter in its own ``WHERE``: exactly one caller deletes at
    the threshold, the other sees no row. The reason is logged without the
    endpoint or keys -- the status alone is what an operator can act on.
    """
    PushSubscription.objects.filter(pk=subscription.pk).update(
        consecutive_failures=F("consecutive_failures") + 1
    )
    deleted, _ = PushSubscription.objects.filter(
        pk=subscription.pk, consecutive_failures__gte=MAX_PERMANENT_FAILURES
    ).delete()
    if deleted:
        stats.removed_subscriptions += 1
        logger.warning(
            "fan push dropped a subscription after %s rejections",
            MAX_PERMANENT_FAILURES,
        )


def prune(now=None) -> int:
    """Drop old sent/dead outbox rows (subscriptions are cleaned on 404/410)."""
    cutoff = (now or timezone.now()) - timedelta(days=RETENTION_DAYS)
    sent, _ = PushOutbox.objects.filter(
        status=PushOutbox.STATUS_SENT, sent_at__lt=cutoff
    ).delete()
    dead, _ = PushOutbox.objects.filter(
        status=PushOutbox.STATUS_DEAD, available_at__lt=cutoff
    ).delete()
    return sent + dead


def status_snapshot(now=None) -> dict:
    """The heartbeat numbers: due backlog, oldest due age and subscriber count."""
    now = now or timezone.now()
    pending = PushOutbox.objects.filter(status=PushOutbox.STATUS_PENDING)
    oldest = (
        pending.order_by("available_at").values_list("available_at", flat=True).first()
    )
    return {
        "pending": pending.count(),
        "due": pending.filter(available_at__lte=now).count(),
        "oldest_due_seconds": (
            max(0, int((now - oldest).total_seconds())) if oldest else 0
        ),
        "subscriptions": PushSubscription.objects.count(),
    }


def run_once(limit: int | None = None, now=None) -> BatchStats:
    """Process one batch; the unit the command's ``--once`` and loop share."""
    stats = BatchStats()
    if not settings.LIVETICKER_PUSH_ENABLED:
        logger.info("fan push is disabled; no sends")
        return stats
    ensure_vapid_keys()
    now = now or timezone.now()
    rows = claim_due(limit or settings.LIVETICKER_PUSH_BATCH_SIZE, now)
    stats.claimed = len(rows)
    for row in rows:
        try:
            outcome = deliver(row, now=now, stats=stats)
        except Exception:  # the worker must survive one bad row
            logger.exception("fan push failed for outbox row %s", row.pk)
            outcome = (
                "retried" if _retry(row, now, "unexpected sender error") else "dead"
            )
        if outcome == "sent":
            stats.sent += 1
        elif outcome == "skipped":
            stats.skipped += 1
        elif outcome == "retried":
            stats.retried += 1
        else:
            stats.dead += 1
    stats.pruned = prune(now)
    logger.info("fan push batch: %s", stats.summary())
    return stats


def run_forever(
    max_batches: int | None = None, limit: int | None = None, sleep=time.sleep
):
    """The long-running loop; ``max_batches`` bounds it for tests."""
    batches = 0
    while max_batches is None or batches < max_batches:
        run_once(limit=limit)
        batches += 1
        if max_batches is None or batches < max_batches:
            sleep(settings.LIVETICKER_PUSH_POLL_SECONDS)
