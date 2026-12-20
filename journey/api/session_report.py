from datetime import timedelta

from django.utils import timezone

from journey.models import Journey
from roster.models import HISTORY_ACTIONS, PlayerHistoryEntry

ROSTER_EVENT_NAMES = {f"roster_{action}" for action, _label in HISTORY_ACTIONS}

JOURNEY_CATEGORIES = {
    "discover": {
        "gameday_designer_opened",
        "template_library_opened",
        "gd_tour_save_template_started",
        "gd_tour_save_template_completed",
        "gd_tour_save_template_skipped",
        "gd_tour_manual_build_started",
        "gd_tour_manual_build_completed",
        "gd_tour_manual_build_skipped",
    },
    "create": {
        "gameday_created",
        "import_executed",
        "export_executed",
        "officials_group_added",
        "template_saved",
        "template_used",
        "gameday_migration_previewed",
        "gameday_migrated",
    },
    "edit": {
        "gameday_edited",
    },
    "live": {
        "game_started",
        "game_completed",
        "game_event_recorded",
        "possession_recorded",
        "halftime_recorded",
        "second_half_started",
        "captain_confirmed",
    },
    "publish": {
        "gameday_published",
    },
    "roster": ROSTER_EVENT_NAMES,
}

CATEGORY_BY_EVENT = {
    event_name: category
    for category, event_names in JOURNEY_CATEGORIES.items()
    for event_name in event_names
}


def categorize_event(event_name):
    """Map an event name to a journey phase category, defaulting to 'other'."""
    return CATEGORY_BY_EVENT.get(event_name, "other")


def _format_dt(value):
    return value.strftime("%Y-%m-%d %H:%M:%S")


def _category_counts(events):
    counts = {}
    for event in events:
        category = event["category"]
        counts[category] = counts.get(category, 0) + 1
    return counts


def _make_event(name, metadata, at):
    return {
        "name": name,
        "category": categorize_event(name),
        "meta": metadata,
        "at": _format_dt(at),
        "_at": at,
    }


def _serialize_session(journey, now):
    """Serialize one Journey into a session with ordered, categorized events."""
    events = [
        _make_event(event.event_name, event.metadata, event.created_at)
        for event in journey.events.all()
    ]
    events.sort(key=lambda event: event["_at"])

    started_at = journey.started_at
    ended_at = journey.ended_at
    duration_s = max(
        0, int(((ended_at if ended_at else now) - started_at).total_seconds())
    )

    return {
        "id": journey.id,
        "user": journey.user.username,
        "started_at": _format_dt(started_at),
        "ended_at": _format_dt(ended_at) if ended_at else None,
        "ongoing": ended_at is None,
        "duration_s": duration_s,
        "event_count": len(events),
        "cat_counts": _category_counts(events),
        "events": events,
        "_user_id": journey.user_id,
        "_started_at": started_at,
        "_ended_at": ended_at,
    }


def _history_rows(cutoff):
    return list(
        PlayerHistoryEntry.objects.filter(
            created_at__gte=cutoff,
            actor__isnull=False,
        )
        .order_by("created_at", "id")
        .values(
            "id",
            "action",
            "created_at",
            "actor_id",
            "actor__username",
            "playerlist__team_id",
            "playerlist__season_id",
            "player_id",
        )
    )


def _roster_event(row):
    return _make_event(
        f"roster_{row['action']}",
        {
            "team_id": row["playerlist__team_id"],
            "season_id": row["playerlist__season_id"],
            "player_id": row["player_id"],
        },
        row["created_at"],
    )


def _matching_session(sessions, row):
    at = row["created_at"]
    candidates = [
        session
        for session in sessions
        if session["_user_id"] == row["actor_id"]
        and session["_started_at"] <= at
        and (session["_ended_at"] is None or at <= session["_ended_at"])
    ]
    return max(candidates, key=lambda session: session["_started_at"], default=None)


def _synthetic_session(rows):
    events = sorted((_roster_event(row) for row in rows), key=lambda e: e["_at"])
    started_at = events[0]["_at"]
    ended_at = events[-1]["_at"]
    return {
        "id": -min(row["id"] for row in rows),
        "user": rows[0]["actor__username"],
        "started_at": _format_dt(started_at),
        "ended_at": _format_dt(ended_at),
        "ongoing": False,
        "duration_s": max(0, int((ended_at - started_at).total_seconds())),
        "event_count": len(events),
        "cat_counts": _category_counts(events),
        "events": events,
        "_user_id": rows[0]["actor_id"],
        "_started_at": started_at,
        "_ended_at": ended_at,
    }


def _merge_roster_history(sessions, history_rows):
    unattached_by_day = {}
    for row in history_rows:
        session = _matching_session(sessions, row)
        if session is None:
            local_day = timezone.localtime(row["created_at"]).date()
            key = (row["actor_id"], local_day)
            unattached_by_day.setdefault(key, []).append(row)
            continue
        session["events"].append(_roster_event(row))
        session["events"].sort(key=lambda event: event["_at"])
        session["cat_counts"] = _category_counts(session["events"])
        session["event_count"] = len(session["events"])

    for rows in unattached_by_day.values():
        sessions.append(_synthetic_session(rows))

    sessions.sort(key=lambda session: session["_started_at"], reverse=True)
    for session in sessions:
        session.pop("_user_id", None)
        session.pop("_started_at", None)
        session.pop("_ended_at", None)
        for event in session["events"]:
            event.pop("_at", None)
    return sessions


def build_session_report(days=7):
    """
    Reconstruct user journeys as per-session timelines from Journey/JourneyEvent
    records plus roster management history within the last `days` days.

    Returns a dict with:
      - sessions: newest first, each with ordered events, category counts and duration
      - summary: session/user/event totals, date range and top event frequencies
    """
    now = timezone.now()
    cutoff = now - timedelta(days=days)

    journeys = list(
        Journey.objects.filter(started_at__gte=cutoff)
        .select_related("user")
        .prefetch_related("events")
        .order_by("-started_at")
    )
    history_rows = _history_rows(cutoff)

    sessions = [_serialize_session(journey, now) for journey in journeys]
    sessions = _merge_roster_history(sessions, history_rows)

    n_events = sum(session["event_count"] for session in sessions)

    top_counts = {}
    for session in sessions:
        for event in session["events"]:
            top_counts[event["name"]] = top_counts.get(event["name"], 0) + 1
    top_events = sorted(top_counts.items(), key=lambda pair: (-pair[1], pair[0]))[:10]

    return {
        "sessions": sessions,
        "summary": {
            "n_sessions": len(sessions),
            "n_users": len({session["user"] for session in sessions}),
            "users": sorted({session["user"] for session in sessions}),
            "n_events": n_events,
            "date_min": sessions[-1]["started_at"] if sessions else None,
            "date_max": sessions[0]["started_at"] if sessions else None,
            "top_events": [list(pair) for pair in top_events],
        },
    }
