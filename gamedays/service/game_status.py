"""A game's status writes outside the scorecard (R3-4).

A game put back to ``Geplant`` is nobody's game: the device lock lives on the
setup row and survives a status reset, so a reset that kept it left the game
startable for the old device only, and every other device was refused with
"läuft auf einem anderen Gerät" on the preparation screen, which has no
release of its own. The Django admin released it already
(``GameinfoAdmin.save_model``); the game API and the schedule form now do
too, through ``release_lock_if_planned``.
"""

from gamedays.service.device_lock import release_device_lock

PLANNED = "geplant"


def is_planned(status) -> bool:
    """``Geplant`` means "not started (yet)": the game is nobody's to score."""
    return str(status or "").strip().lower() == PLANNED


def release_lock_if_planned(game) -> int:
    """Release the device lock of a game whose status is ``Geplant``.

    Call it after the status was saved. Returns how many setup rows were
    cleared (0 when the game is not planned or was not locked).
    """
    if not is_planned(game.status):
        return 0
    return release_device_lock(game.pk)
