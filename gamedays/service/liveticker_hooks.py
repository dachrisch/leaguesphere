"""Gamedays-side access point for the liveticker feed hook (Phase 1, #2537)."""

from __future__ import annotations

from gamedays.service.registry import get


def live_feed(gameday_ids):
    return get("live_feed")(gameday_ids)


def today_statuses():
    return get("today_statuses")()


def gameday_ticker_url(gameday):
    return get("gameday_ticker_url")(gameday)


def league_calendar_url(league_id):
    return get("league_calendar_url")(league_id)


def team_calendar_url(team_id):
    return get("team_calendar_url")(team_id)
