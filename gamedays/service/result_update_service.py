"""Game-result edits behind the result API views.

``GameResultUpdateAPIView.patch`` used to carry this body inline. It lives here
so the transaction/lock ordering, the score rules and the event-log correction
are testable without an HTTP request and shared by any future writer.
"""

import logging

from django.db import transaction
from django.utils import timezone

from gameevents.service.projector import InvalidEnvelope
from gameevents.service.result import NegativeResult, record_result_correction
from gamedays.models import Gameday, Gameinfo, Gameresult
from gamedays.service import designer_hooks
from gamedays.service.score_service import ScoreInputError, split_score

logger = logging.getLogger(__name__)


class ResultUpdateError(Exception):
    """A result edit the view turns into a 400 with this message."""

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


def update_game_result(
    game, *, halftime_score, final_score, author, record_correction=None
):
    """Apply a halftime/final score edit to ``game`` and return the game.

    ``record_correction`` defaults to the real event-log writer; the view
    passes the function resolved through ``gamedays.api.views`` so the
    cross-app projection-failure tests can patch it.
    """
    record = record_correction or record_result_correction

    with transaction.atomic():
        # Lock before the first read, in the order every result writer
        # uses (Gameresult, then Gameinfo). On MySQL REPEATABLE READ the
        # snapshot starts at the first plain read; taken after the locks it
        # sees a scorecard submission that committed while we waited, so
        # the correction below does not reuse its seq.
        list(
            Gameresult.objects.select_for_update().filter(gameinfo=game).order_by("pk")
        )
        game = Gameinfo.objects.select_for_update().get(pk=game.pk)
        home_res = Gameresult.objects.filter(gameinfo=game, isHome=True).first()
        away_res = Gameresult.objects.filter(gameinfo=game, isHome=False).first()
        home_fh = (home_res.fh if home_res else 0) or 0
        away_fh = (away_res.fh if away_res else 0) or 0
        # Old rows may carry a negative `sh` from the permissive staff path;
        # the shared rule must not choke on them.
        home_sh = max(0, (home_res.sh if home_res else 0) or 0)
        away_sh = max(0, (away_res.sh if away_res else 0) or 0)

        try:
            if halftime_score is not None:
                if game.status == Gameinfo.STATUS_PUBLISHED or game.status == "Geplant":
                    game.status = Gameinfo.STATUS_IN_PROGRESS
                home = split_score(1, halftime_score.get("home", 0), home_fh, home_sh)
                away = split_score(1, halftime_score.get("away", 0), away_fh, away_sh)
                home_fh, home_sh = home.fh, home.sh
                away_fh, away_sh = away.fh, away.sh
                # Sync to Gameresult records.
                # Queryset .update() bypasses save(), so auto_now would not
                # fire: stamp explicitly. The games ETag depends on
                # Max(updated_at).
                Gameresult.objects.filter(gameinfo=game, isHome=True).update(
                    fh=home_fh, sh=home_sh, updated_at=timezone.now()
                )
                Gameresult.objects.filter(gameinfo=game, isHome=False).update(
                    fh=away_fh, sh=away_sh, updated_at=timezone.now()
                )

            if final_score is not None:
                home = split_score(2, final_score.get("home", 0), home_fh, home_sh)
                away = split_score(2, final_score.get("away", 0), away_fh, away_sh)
                game.status = Gameinfo.STATUS_COMPLETED
                Gameresult.objects.filter(gameinfo=game, isHome=True).update(
                    fh=home.fh, sh=home.sh, updated_at=timezone.now()
                )
                Gameresult.objects.filter(gameinfo=game, isHome=False).update(
                    fh=away.fh, sh=away.sh, updated_at=timezone.now()
                )
        except ScoreInputError as error:
            # Deliberate tightening: a final below the first half is a 400,
            # not a committed negative second half. Negative input keeps
            # the result edit's established message.
            transaction.set_rollback(True)
            detail = (
                "The result cannot be recorded: each team's score must be "
                "a non-negative number."
                if error.reason == "non-negative"
                else "The final score cannot be below the first-half score."
            )
            raise ResultUpdateError(detail) from error

        game.save()

        # A v2-owned game is served from its event projection (ADR-0026):
        # record the edit as a correction so the liveticker and the feed
        # show the entered result, not the last scorecard score.
        try:
            record(game, author=author)
        except NegativeResult:
            # Roll the whole edit back: the result and the log must not
            # disagree. Fixed messages: the exception text is internal
            # (CodeQL py/stack-trace-exposure).
            transaction.set_rollback(True)
            raise ResultUpdateError(
                "The result cannot be recorded: each team's score must be "
                "a non-negative number."
            ) from None
        except InvalidEnvelope:
            logger.exception(
                "Result edit of game %s could not be recorded in its event log",
                game.pk,
            )
            transaction.set_rollback(True)
            raise ResultUpdateError(
                "The result cannot be recorded in this game's "
                "event log. Please contact an administrator."
            ) from None

        # Mirror the result onto the designer canvas node so its scores
        # survive a reload without the client PUTting the whole state.
        designer_hooks.sync_canvas_node_scores(game, halftime_score, final_score)

        # Update gameday status
        gameday = game.gameday
        if gameday.status == Gameday.STATUS_PUBLISHED:
            gameday.status = Gameday.STATUS_IN_PROGRESS
            gameday.save()

        # Check if all games are completed
        all_games = Gameinfo.objects.filter(gameday=gameday)
        if all(g.status == Gameinfo.STATUS_COMPLETED for g in all_games):
            gameday.status = Gameday.STATUS_COMPLETED
            gameday.save()

    return game
