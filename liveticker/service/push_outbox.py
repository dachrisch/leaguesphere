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
from gamedays.signals import game_milestone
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


def connect():
    """Connect the receiver; ``dispatch_uid`` makes repeated calls a no-op."""
    game_milestone.connect(enqueue_game_milestone, dispatch_uid=RECEIVER_ID)
