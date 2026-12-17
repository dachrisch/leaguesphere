"""The liveticker receiver of gamedays' game milestones (F2.2).

It writes one ``PushOutbox`` row in the same transaction as the game write.
The unique ``dedupe_key`` makes repeated signals, retries and two concurrent
writers enqueue exactly once; sending and payload rendering belong to the
F2.5 worker, never here.
"""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from gamedays.models import Gameday, Gameinfo
from gamedays.signals import game_milestone, gameday_notice_changed
from liveticker.models import PushOutbox

#: A touchdown alert waits this long: an undo or a score correction inside
#: the window is visible by the time the sender reads the game.
TOUCHDOWN_DELAY_SECONDS = 45
RECEIVER_ID = "liveticker.push_outbox"


def push_enabled() -> bool:
    """The deployment switch shared by the receivers and the push API."""
    return bool(getattr(settings, "LIVETICKER_PUSH_ENABLED", False))


def dedupe_key(kind, game_id, ref=""):
    """Stable natural key of one milestone (the outbox's unique column)."""
    if kind == PushOutbox.KIND_TOUCHDOWN:
        return f"game:{game_id}:td:{ref}"
    return f"game:{game_id}:{kind}"


def enqueue_game_milestone(sender, kind, game_id, ref="", **kwargs):
    """Write the outbox row for one milestone, or nothing for a draft game."""
    if not push_enabled():
        # The worker sends nothing while the feature is off: a queued row
        # would only wait and go out as a stale alert once it is turned on.
        return
    game = (
        Gameinfo.objects.filter(pk=game_id)
        .select_related("gameday")
        .only("pk", "status", "gameday_id", "gameday__status")
        .first()
    )
    if (
        game is None
        or game.gameday.status == Gameday.STATUS_DRAFT
        or game.status == Gameinfo.STATUS_DRAFT
    ):
        # Not public yet: never alert on a draft gameday or a draft game.
        return
    available_at = timezone.now()
    if kind == PushOutbox.KIND_TOUCHDOWN:
        available_at += timedelta(seconds=TOUCHDOWN_DELAY_SECONDS)
    # One INSERT instead of get_or_create's SELECT + INSERT: the unique
    # dedupe_key is the idempotency, so the read adds nothing. The conflict
    # is ignored, not an error (a repeat of the same milestone).
    PushOutbox.objects.bulk_create(
        [
            PushOutbox(
                dedupe_key=dedupe_key(kind, game_id, ref),
                kind=kind,
                game=game,
                gameday=game.gameday,
                ref=str(ref),
                available_at=available_at,
            )
        ],
        ignore_conflicts=True,
    )


NOTICE_DEDUPE_PREFIX = "notice"


def notice_dedupe_key(gameday_id, ref):
    return f"{NOTICE_DEDUPE_PREFIX}:{gameday_id}:{ref}"


def enqueue_gameday_notice(sender, gameday_id, ref="", **kwargs):
    """One outbox row per active notice content; a clear cancels pending ones.

    The ref is the notice's content hash, so saving the same notice twice
    dedupes and an edited message is a new row. A clear sends no push in v1
    but must not leave an older notice in the queue to deliver later.
    """
    if not push_enabled():
        # Same as the milestone receiver: the worker sends nothing while the
        # feature is off, so a queued notice would only age in the backlog.
        return
    if not ref:
        PushOutbox.objects.filter(
            gameday_id=gameday_id,
            kind=PushOutbox.KIND_NOTICE,
            status=PushOutbox.STATUS_PENDING,
        ).update(status=PushOutbox.STATUS_DEAD, last_error="notice cleared")
        return
    gameday = (
        Gameday.objects.filter(pk=gameday_id)
        .select_related("notice")
        .only("pk", "status", "notice__kind", "notice__message")
        .first()
    )
    if gameday is None or gameday.status == Gameday.STATUS_DRAFT:
        # Not public: a draft gameday never pushes.
        return
    notice = getattr(gameday, "notice", None)
    if notice is None or not notice.message:
        # Cleared between the signal and this read, or a direct-DB row with
        # no text: nothing to announce (the public payload hides it too).
        return
    PushOutbox.objects.bulk_create(
        [
            PushOutbox(
                dedupe_key=notice_dedupe_key(gameday_id, ref),
                kind=PushOutbox.KIND_NOTICE,
                gameday=gameday,
                ref=ref,
                notice_payload={"kind": notice.kind, "message": notice.message},
            )
        ],
        ignore_conflicts=True,
    )


def connect():
    """Connect the receivers; ``dispatch_uid`` makes repeated calls a no-op."""
    game_milestone.connect(enqueue_game_milestone, dispatch_uid=RECEIVER_ID)
    gameday_notice_changed.connect(
        enqueue_gameday_notice, dispatch_uid=f"{RECEIVER_ID}.notice"
    )
