"""The one place that turns a cumulative score into the stored halves."""

from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from gamedays.models import Gameresult, Gameinfo


class GameFinished(Exception):
    """The game was finished by the time its row lock was held (R3-4)."""


class ScoreInputError(ValueError):
    """The requested score is not a valid cumulative half score.

    ``reason`` lets the caller choose a stable HTTP detail without matching
    the human-readable message text.
    """

    def __init__(self, message: str, *, reason: str = "invalid") -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class HalfScore:
    """One side's stored ``fh``/``sh`` after a cumulative entry."""

    fh: int
    sh: int


def _non_negative_int(value, field: str) -> int:
    # bool is an int subclass; a checkbox must not become 1.
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ScoreInputError(
            f"{field} must be a non-negative integer", reason="non-negative"
        )
    return value


def split_score(half, entered, fh, sh) -> HalfScore:
    """Return the stored first/second-half pair for one side.

    ``half=1`` writes the first-half score and keeps the second half.
    ``half=2`` keeps the first half and derives the second-half delta, so the
    cumulative entry is the total the official sees on the board.
    """
    if isinstance(half, bool) or half not in (1, 2):
        raise ScoreInputError("half must be 1 or 2", reason="half")
    entered = _non_negative_int(entered, "score")
    fh = _non_negative_int(fh, "first half")
    sh = _non_negative_int(sh, "second half")
    if half == 1:
        return HalfScore(fh=entered, sh=sh)
    if entered < fh:
        raise ScoreInputError(
            "the total cannot be below the first-half score", reason="below-first"
        )
    return HalfScore(fh=fh, sh=entered - fh)


def set_cumulative_score(game, *, half, home, away, author=None) -> dict:
    """Write the cumulative half score and keep the projection in step.

    ``half`` is the half being entered. ``home``/``away`` are the current
    cumulative totals at that point: half 1 sets ``fh`` and leaves ``sh``;
    half 2 keeps ``fh`` and derives ``sh``. The game's status is not changed.
    """
    # Imported here to avoid the gamedays <-> gameevents import cycle at module
    # load; ``gameevents.service.result`` itself imports ``gamedays.models``.
    from gameevents.service.result import record_result_correction
    from gamedays.service import designer_hooks

    with transaction.atomic():
        rows = list(
            Gameresult.objects.select_for_update().filter(gameinfo=game).order_by("pk")
        )
        locked = Gameinfo.objects.select_for_update().get(pk=game.pk)
        # The caller refused a finished game before; a finalize may have
        # committed since. Under the lock the answer is final.
        if (locked.status or "").strip().lower() == Gameinfo.STATUS_COMPLETED:
            raise GameFinished(game.pk)
        home_row = next((row for row in rows if row.isHome), None)
        away_row = next((row for row in rows if not row.isHome), None)
        if home_row is None or away_row is None:
            raise ScoreInputError("the game has no complete home/away result")

        # A staff edit may have left a negative second half; the new rule must
        # not choke on historical rows.
        home_half = split_score(half, home, home_row.fh or 0, max(0, home_row.sh or 0))
        away_half = split_score(half, away, away_row.fh or 0, max(0, away_row.sh or 0))

        now = timezone.now()
        Gameresult.objects.filter(pk=home_row.pk).update(
            fh=home_half.fh, sh=home_half.sh, updated_at=now
        )
        Gameresult.objects.filter(pk=away_row.pk).update(
            fh=away_half.fh, sh=away_half.sh, updated_at=now
        )
        # The games ETag reads Max(updated_at); the queryset update above
        # bypasses auto_now on the game row as well.
        locked.save(update_fields=["updated_at"])

        record_result_correction(locked, author=author)
        designer_hooks.sync_canvas_node_scores(
            locked,
            {"home": home_half.fh, "away": away_half.fh},
            {
                "home": home_half.fh + home_half.sh,
                "away": away_half.fh + away_half.sh,
            },
        )

        return {
            "half": half,
            "home": home_half.fh + home_half.sh,
            "away": away_half.fh + away_half.sh,
            "fh": {"home": home_half.fh, "away": away_half.fh},
            "sh": {"home": home_half.sh, "away": away_half.sh},
        }
