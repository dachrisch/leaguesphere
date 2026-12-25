"""When play moves a gameday's lifecycle status.

The one rule for every writer of a game's progress: the scorecard
(``GameService``), the manual result entry (``result_update_service``) and the
classic schedule form (``GamedayFormService``).
"""

from django.utils import timezone

from gamedays.models import Gameday, Gameinfo

NOT_PLAYED = (Gameday.STATUS_DRAFT, Gameday.STATUS_PUBLISHED)


def advance_gameday_status(gameday_id, *, game_started=False) -> None:
    """Follow the gameday's games: IN_PROGRESS on the first one, COMPLETED
    once every game is finished.

    A correction of a finished gameday leaves it finished; only a game that
    *starts* reopens it (a Swiss round is generated after the previous one
    ended). In a draft with a played game somebody forgot to publish: it moves on
    like a published one and thereby becomes public.

    Call it after the transaction's writes to games, so nothing waits for a
    game while holding the gameday's row lock. The lock makes the last two
    games of a day wait for each other, so the later one sees both finished.
    But call it *before* inserting a row that references the gameday (a push
    message): that takes a shared lock on the gameday, and two transactions
    that both hold one deadlock here.
    """
    gameday = Gameday.objects.select_for_update().get(pk=gameday_id)
    unfinished = Gameinfo.objects.filter(gameday_id=gameday_id).exclude(
        status=Gameinfo.STATUS_COMPLETED
    )
    if not unfinished.exists():
        status = Gameday.STATUS_COMPLETED
    elif gameday.status in NOT_PLAYED or game_started:
        status = Gameday.STATUS_IN_PROGRESS
    else:
        return
    if status != gameday.status:
        gameday.status = status
        gameday.published_at = gameday.published_at or timezone.now()
        gameday.save(update_fields=["status", "published_at"])
