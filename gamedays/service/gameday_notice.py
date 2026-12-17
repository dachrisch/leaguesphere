"""Set or clear a gameday's public notice (F5.1)."""

from django.db import transaction

from gamedays.models import GamedayNotice


def save_notice(gameday, *, kind, message, user, clear=False):
    """Set the one notice of ``gameday``, or clear it.

    ``clear`` removes it regardless of kind and message (an existing
    cancellation has a default message, so emptying the text could not remove
    it); an empty message clears an info notice. The row write and the
    ``updated_at`` bump share one transaction, always -- the caller's
    ``audited_write`` transaction is conditional on write audit.

    The audit entry of the staff page records the ``Gameday`` diff (its
    ``updated_at``); the notice's own attribution lives in
    ``GamedayNotice.updated_by``, not in the audit payload.
    """
    with transaction.atomic():
        if clear or not message:
            GamedayNotice.objects.filter(gameday=gameday).delete()
        else:
            GamedayNotice.objects.update_or_create(
                gameday=gameday,
                defaults={"kind": kind, "message": message, "updated_by": user},
            )
        # Explicit partial save: Gameday.save() forces updated_at into
        # update_fields, so this is exactly one UPDATE of the freshness column.
        gameday.save(update_fields=["updated_at"])
