"""A game's status writes outside the scorecard (R3-4).

A game put back to ``Geplant`` is nobody's game: the device lock lives on the
setup row and survives a status reset, so a reset that kept it left the game
startable for the old device only, and every other device was refused with
"läuft auf einem anderen Gerät" on the preparation screen, which has no
release of its own. Under the new rules a team manager cannot release a lock
(``game.release_lock`` is the league admin's), so where ``scoring`` is *on*
the game API and the schedule form release it on a reset, as the Django admin
always did. Where the area is *off* or in *shadow*, staff release locks as
today and a reset changes nothing (D33: *off* is today's behaviour).
"""

from django.db import transaction

from core.authz import ON, Actor, mode_for
from gamedays.models import Gameinfo
from gamedays.service.device_lock import release_device_lock

PLANNED = "geplant"


def is_planned(status) -> bool:
    """``Geplant`` means "not started (yet)": the game is nobody's to score."""
    return str(status or "").strip().lower() == PLANNED


def scoring_on(game) -> bool:
    """Whether the game's league has ``scoring`` *on* (the rollout mode, read
    without deciding anything: no shadow count, no grant lookup)."""
    # a fresh actor, not the shared ``ANONYMOUS``: it caches the rollout rows
    # for this one question, which reads them twice
    return mode_for(Actor(), "game.release_lock", game) == ON


def release_lock_if_planned(game) -> int:
    """Release the device lock of a game reset to ``Geplant`` where ``scoring``
    is *on*. Call it after the status was saved; returns how many setup rows
    were cleared (0 when nothing was released).

    The release re-reads the status under the game's row lock, the lock a
    setup PUT ("Spiel starten") holds while it starts the game and stores its
    device: a game started between the reset and the release keeps its lock.
    """
    if not is_planned(game.status) or not scoring_on(game):
        return 0
    with transaction.atomic():
        status = (
            Gameinfo.objects.select_for_update()
            .filter(pk=game.pk)
            .values_list("status", flat=True)
            .first()
        )
        if not is_planned(status):
            return 0
        return release_device_lock(game.pk)
