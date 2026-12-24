"""Deploy gate: are games running or about to start? (counts only)

CircleCI's ``auto_approve_hold_production`` job asks this before it approves a
production deploy on its own. It used to read the game-progress feed
anonymously; that feed now requires sign-in (#3244), so the rule lives here and
``/api/deploy-gate/`` serves its counts.

The rule mirrors the job's former jq logic exactly:

- **active**: games on gamedays dated *today* (Europe/Berlin) whose status is
  neither finished (``Gameinfo.STATUS_COMPLETED``) nor planned
  (``Gameinfo.STATUS_PUBLISHED``). Stale statuses on past gamedays (a game left
  in "2. Halbzeit") do not count.
- **upcoming**: games, whatever their status, whose gameday date + ``scheduled``
  (a Berlin wall-clock time) falls in ``[now, now + 4h]``. ``now`` is truncated
  to the second, as the job compared whole epoch seconds.

Draft gamedays are **included**, unlike the game-progress feed (which hid them
through ``hide_drafts(..., legacy_public=True)``). A gameday can be unlocked
back to DRAFT on the morning of play (unlocking is only refused once results
exist), and its games still start on time. Counting drafts can at worst report
a false "busy", which only costs a manual approval; hiding them could report a
false "idle" and deploy during a game.
"""

from datetime import date, datetime, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.db.models import Count, Q
from django.utils import timezone

from gamedays.models import Gameinfo

DEPLOY_GATE_WINDOW_HOURS = 4
DEPLOY_GATE_TIME_ZONE = ZoneInfo("Europe/Berlin")

# Game statuses that mean "not being played right now".
NOT_ACTIVE_STATUSES = (Gameinfo.STATUS_COMPLETED, Gameinfo.STATUS_PUBLISHED)


def _starts_between(start: datetime, end: datetime) -> Q:
    """Games whose gameday date + scheduled time lies in ``[start, end]``.

    ``start`` and ``end`` are Berlin wall-clock datetimes at most a few hours
    apart, so the window spans one date or two consecutive dates.
    """
    start_date, start_time = start.date(), start.time()
    end_date, end_time = end.date(), end.time()
    if start_date == end_date:
        return Q(
            gameday__date=start_date,
            scheduled__gte=start_time,
            scheduled__lte=end_time,
        )
    return Q(gameday__date=start_date, scheduled__gte=start_time) | Q(
        gameday__date=end_date, scheduled__lte=end_time
    )


def _berlin_now(now: datetime | None) -> datetime:
    current = timezone.now() if now is None else now
    return current.astimezone(DEPLOY_GATE_TIME_ZONE).replace(microsecond=0)


def _window_end(start: datetime) -> datetime:
    # Add real (UTC) hours, not wall-clock hours, so a DST change inside the
    # window still yields four elapsed hours -- like the job's epoch maths.
    elapsed = start.astimezone(dt_timezone.utc) + timedelta(
        hours=DEPLOY_GATE_WINDOW_HOURS
    )
    return elapsed.astimezone(DEPLOY_GATE_TIME_ZONE)


def deploy_gate_counts(now: datetime | None = None) -> dict:
    """Active and upcoming game counts, in one aggregate query.

    ``now`` (an aware datetime) defaults to ``timezone.now()``.
    """
    start = _berlin_now(now)
    end = _window_end(start)
    today: date = start.date()
    counts = Gameinfo.objects.filter(
        gameday__date__in=sorted({today, end.date()})
    ).aggregate(
        active_games=Count(
            "pk",
            filter=Q(gameday__date=today) & ~Q(status__in=NOT_ACTIVE_STATUSES),
        ),
        upcoming_games=Count("pk", filter=_starts_between(start, end)),
    )
    return {
        "active_games": counts["active_games"],
        "upcoming_games": counts["upcoming_games"],
        "window_hours": DEPLOY_GATE_WINDOW_HOURS,
        "checked_at": start.isoformat(),
    }
