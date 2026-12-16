"""Set or clear a gameday's public notice (F5.1)."""

from gamedays.models import GamedayNotice


def save_notice(gameday, *, kind, message, user):
    """Set the one notice of ``gameday``, or clear it with an empty message.

    Always bumps the gameday's ``updated_at``: the gameday list ETag is built
    from it, so a client that cached the gameday must see the notice change
    (and F5.2's public payload gets a new version too).
    """
    if not message:
        GamedayNotice.objects.filter(gameday=gameday).delete()
    else:
        GamedayNotice.objects.update_or_create(
            gameday=gameday,
            defaults={"kind": kind, "message": message, "updated_by": user},
        )
    # Explicit partial save: Gameday.save() forces updated_at into
    # update_fields, so this is exactly one UPDATE of the freshness column.
    gameday.save(update_fields=["updated_at"])
