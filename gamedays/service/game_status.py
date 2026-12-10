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

from core.authz import ANONYMOUS, decide
from gamedays.service.device_lock import release_device_lock

PLANNED = "geplant"


def is_planned(status) -> bool:
    """``Geplant`` means "not started (yet)": the game is nobody's to score."""
    return str(status or "").strip().lower() == PLANNED


def scoring_on(game) -> bool:
    """Whether the game's league has ``scoring`` *on*.

    Asked through ``decide()``, the one door to the rollout switch: its legacy
    thunk runs in *off* and *shadow* only, so a thunk that never ran means
    *on*. The anonymous actor holds nothing and carries no cache, so the
    question costs the rollout rows and no grant lookup; in *shadow* it is
    one agreeing decision (both answers ``False``).
    """
    legacy_asked = []

    def legacy() -> bool:
        legacy_asked.append(True)
        return False

    decide(ANONYMOUS, "game.release_lock", game, legacy=legacy)
    return not legacy_asked


def release_lock_if_planned(game) -> int:
    """Release the device lock of a game reset to ``Geplant`` where ``scoring``
    is *on*. Call it after the status was saved; returns how many setup rows
    were cleared (0 when nothing was released)."""
    if not is_planned(game.status) or not scoring_on(game):
        return 0
    return release_device_lock(game.pk)
