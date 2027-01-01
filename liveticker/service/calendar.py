"""RFC 5545 calendar feeds for team, league and gameday subscriptions (F3).

The generator is pure Python: it receives already-loaded events and returns a
``text/calendar`` body, so the escaping, folding and timezone rules are unit
testable without a database. The scope helpers at the bottom are the only
ORM-aware part: they apply the public visibility rule (published gamedays
only) and the "no placeholder teams" rule, and produce the aggregate the
ETag is built from.

Times are stored as Berlin wall-clock (``Gameday.date`` + ``Gameinfo.scheduled``)
and emitted as UTC instants; the length of an event comes from the sport
definition's ``periods`` block, not from a hard-coded half length.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from django.db.models import Count, Max, Prefetch, QuerySet
from django.utils import timezone

from core.url_service import UrlService
from gameevents.service.rules import load_rules
from gamedays.constants import LEAGUE_GAMEDAY_DETAIL
from gamedays.models import (
    GamedayNotice,
    Gameday,
    Gameinfo,
    Gameresult,
    League,
    Team,
)
from gamedays.service.draft_visibility import hide_drafts
from gamedays.service.fan_display import team_display_label
from liveticker.constants import LIVETICKER_V2_GAME

BERLIN = ZoneInfo("Europe/Berlin")
UTC = dt.timezone.utc
#: Event length when the sport definition has no usable ``periods`` block.
DEFAULT_GAME_MINUTES = 60
PRODID = "-//LeagueSphere//Liveticker Calendar//DE"
UID_DOMAIN = "leaguesphere"

# Berlin's DST rules, stated once: the events themselves are UTC, but a
# subscriber that displays the feed in local time needs the zone to resolve
# them, and Apple/Google read X-WR-TIMEZONE together with this block.
VTIMEZONE_LINES = (
    "BEGIN:VTIMEZONE",
    "TZID:Europe/Berlin",
    "BEGIN:DAYLIGHT",
    "TZOFFSETFROM:+0100",
    "TZOFFSETTO:+0200",
    "TZNAME:CEST",
    "DTSTART:19700329T020000",
    "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU",
    "END:DAYLIGHT",
    "BEGIN:STANDARD",
    "TZOFFSETFROM:+0200",
    "TZOFFSETTO:+0100",
    "TZNAME:CET",
    "DTSTART:19701025T030000",
    "RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU",
    "END:STANDARD",
    "END:VTIMEZONE",
)


@dataclass(frozen=True)
class CalendarGame:
    """One VEVENT worth of data; already resolved to real teams."""

    gameday_id: int
    game_id: int
    date: dt.date
    start: dt.time
    home: str
    away: str
    location: str
    url: str
    #: The gameday's public detail page (schedule, venue, all of its games).
    gameday_url: str
    #: The gameday carries an active cancellation notice (F5.2).
    cancelled: bool = False

    @property
    def uid(self) -> str:
        # Stable across reschedules: the calendar entry is the game slot, not
        # its time or its teams.
        return f"ls-gameday-{self.gameday_id}-game-{self.game_id}@{UID_DOMAIN}"


@dataclass(frozen=True)
class CalendarScope:
    """A resolved feed target: its display name and its visible games."""

    kind: str
    name: str
    games: QuerySet


@dataclass(frozen=True)
class CalendarState:
    """What one request needs: the scope (``None`` = unknown id) and its ETag."""

    scope: CalendarScope | None
    etag: str


def game_minutes(rules: dict | None = None) -> int:
    """How long one game blocks a calendar: periods plus intermissions.

    The fallback is deliberately not a half length: a sport definition that
    loses its ``periods`` block still has to produce a usable event.
    """
    periods = (rules if rules is not None else load_rules()).get("periods") or {}
    count = periods.get("count")
    length = periods.get("length_minutes")
    if not count or not length:
        return DEFAULT_GAME_MINUTES
    intermission = periods.get("intermission_minutes") or 0
    return int(count * length + (count - 1) * intermission)


def kickoff(event: CalendarGame) -> dt.datetime:
    """The event start as an aware UTC instant from Berlin wall-clock.

    ``fold=0`` is deliberate: on the DST-change night a wall-clock time such
    as 02:30 on 2026-10-25 exists twice. The calendar picks the first
    occurrence (still CEST, 00:30 UTC) -- the same reading the ticker shows,
    since it displays the stored wall-clock time without a zone.
    """
    local = dt.datetime.combine(event.date, event.start).replace(tzinfo=BERLIN)
    return local.astimezone(UTC)


def format_utc(value: dt.datetime) -> str:
    """RFC 5545 UTC date-time (``YYYYMMDDTHHMMSSZ``)."""
    return value.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def escape_text(value: str) -> str:
    """Escape a TEXT value (RFC 5545 §3.3.11): backslash, ;, , and newlines."""
    text = str(value or "")
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\r", "\\n")
        .replace("\n", "\\n")
    )


def fold_line(line: str, limit: int = 75) -> str:
    """Fold one content line at ``limit`` octets (RFC 5545 §3.1).

    Folding is byte based but never splits a UTF-8 character: German team
    names are full of two-byte letters. Continuation lines start with one
    space, which counts against their own limit.
    """
    if len(line.encode("utf-8")) <= limit:
        return line
    parts = []
    current = ""
    current_length = 0
    budget = limit
    for char in line:
        char_length = len(char.encode("utf-8"))
        if current_length + char_length > budget and current:
            parts.append(current)
            current = char
            current_length = char_length
            budget = limit - 1
        else:
            current += char
            current_length += char_length
    parts.append(current)
    return "\r\n ".join(parts)


def build_calendar(
    events: list[CalendarGame], calname: str, now: dt.datetime | None = None
) -> str:
    """The complete ``text/calendar`` body for ``events``."""
    stamp = format_utc(now or timezone.now())
    minutes = game_minutes()
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{escape_text(calname)}",
        f"X-WR-TIMEZONE:{BERLIN.key}",
        *VTIMEZONE_LINES,
    ]
    for event in events:
        lines.extend(_event_lines(event, stamp, minutes))
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold_line(line) for line in lines) + "\r\n"


def _event_lines(event: CalendarGame, stamp: str, minutes: int) -> list[str]:
    start = kickoff(event)
    end = start + dt.timedelta(minutes=minutes)
    lines = [
        "BEGIN:VEVENT",
        f"UID:{event.uid}",
        f"DTSTAMP:{stamp}",
        f"DTSTART:{format_utc(start)}",
        f"DTEND:{format_utc(end)}",
        f"SUMMARY:{escape_text(f'{event.home} – {event.away}')}",
    ]
    if event.cancelled:
        # F5.2: a cancelled gameday cancels every one of its events; the UID
        # stays, so subscribers see the existing entry cancelled, not a new one.
        lines.append("STATUS:CANCELLED")
    if event.location:
        lines.append(f"LOCATION:{escape_text(event.location)}")
    description = f"Spieltag: {event.gameday_url}\nLiveticker: {event.url}"
    lines.append(f"DESCRIPTION:{escape_text(description)}")
    lines.append("END:VEVENT")
    return lines


def calendar_scope(kind: str, object_id: int) -> CalendarScope | None:
    """The feed target for ``kind``/``object_id``, or ``None`` when unknown.

    Public visibility only: ``legacy_public=True`` keeps drafts hidden for
    everyone in every rollout mode, which is what a subscription URL shared
    between people can promise. Games without both teams assigned are dropped
    later, in :func:`calendar_games` (the UI shows placeholder names there).
    """
    if kind == "team":
        team = (
            Team.objects.filter(pk=object_id)
            .select_related("club")
            .only(
                "pk",
                "name",
                "description",
                "display_name",
                "is_sg",
                "club_id",
                "club__name",
                "club__display_name",
                "category",
            )
            .first()
        )
        if team is None:
            return None
        name = team_display_label(team)
        games = Gameinfo.objects.filter(gameresult__team_id=object_id)
    elif kind == "league":
        league = League.objects.filter(pk=object_id).only("pk", "name").first()
        if league is None:
            return None
        name = league.name
        games = Gameinfo.objects.filter(gameday__league_id=object_id)
    elif kind == "gameday":
        gameday = (
            hide_drafts(Gameday.objects.filter(pk=object_id), None, legacy_public=True)
            .only("pk", "name")
            .first()
        )
        if gameday is None:
            return None
        name = gameday.name
        games = Gameinfo.objects.filter(gameday_id=object_id)
    else:  # pragma: no cover -- routes only pass the three known kinds
        raise ValueError(f"unknown calendar kind {kind!r}")

    games = hide_drafts(games, None, "gameday__", legacy_public=True)
    games = games.exclude(status=Gameinfo.STATUS_DRAFT)
    return CalendarScope(kind=kind, name=name, games=games)


def calendar_state(kind: str, object_id: int) -> CalendarState:
    """Resolve the scope and an ETag over everything the feed renders.

    The aggregate covers rows *and* versions: a count alone would miss an edit
    to an existing game, and ``Gameinfo.updated_at`` alone would miss a team
    assignment or a team rename (those touch ``Gameresult``/``Team``).
    """
    scope = calendar_scope(kind, object_id)
    if scope is None:
        return CalendarState(scope=None, etag='"missing"')
    aggregate = scope.games.aggregate(
        count=Count("pk"),
        latest_game=Max("updated_at"),
        latest_gameday=Max("gameday__updated_at"),
        # A notice changes the feed (STATUS:CANCELLED) without touching a
        # game row, so its version belongs to the ETag.
        latest_notice=Max("gameday__notice__updated_at"),
    )
    latest_result = Gameresult.objects.filter(gameinfo__in=scope.games).aggregate(
        latest=Max("updated_at")
    )["latest"]
    latest_team = Team.objects.filter(gameresult__gameinfo__in=scope.games).aggregate(
        latest=Max("updated_at"), latest_club=Max("club__updated_at")
    )
    signature = ":".join(
        str(part)
        for part in (
            kind,
            object_id,
            # The scope's own name is part of the feed (X-WR-CALNAME), and
            # League has no updated_at at all: a rename must bust the ETag
            # even when no game row changes.
            scope.name,
            aggregate["count"],
            aggregate["latest_game"],
            aggregate["latest_gameday"],
            aggregate["latest_notice"],
            latest_result,
            latest_team["latest"],
            latest_team["latest_club"],
        )
    )
    return CalendarState(
        scope=scope, etag=f'"{hashlib.md5(signature.encode()).hexdigest()}"'
    )


def calendar_name(scope: CalendarScope) -> str:
    return f"LeagueSphere – {scope.name}"


def calendar_games(games: QuerySet) -> list[CalendarGame]:
    """Renderable events of ``games``, skipping games without two real teams.

    "Real" here means an assigned ``Gameresult.team``: an unresolved bracket
    slot is a NULL team (the ticker then shows a designer placeholder name),
    so the calendar stays silent until the slot resolves. Assigned Team rows
    are kept even when their name looks like a placeholder (``Gewinner HF1``):
    the domain model has no placeholder marker, and the ticker page shows them
    too, so the feed must not hide a game the page displays. A game whose two
    sides resolve to the same team is skipped as well -- it would emit two
    VEVENTs with one UID.
    """
    events = []
    rows = games.select_related("gameday", "gameday__notice").prefetch_related(
        Prefetch(
            "gameresult_set",
            queryset=Gameresult.objects.select_related("team", "team__club"),
        )
    )
    for game in rows.order_by("gameday__date", "scheduled", "field", "pk"):
        results = list(game.gameresult_set.all())
        home = next((r.team for r in results if r.isHome and r.team_id), None)
        away = next((r.team for r in results if not r.isHome and r.team_id), None)
        if home is None or away is None or home.pk == away.pk:
            # Unassigned slot (or a degenerate both-sides team): the ticker
            # shows a placeholder name here, the calendar stays silent until
            # a real team exists.
            continue
        notice = getattr(game.gameday, "notice", None)
        events.append(
            CalendarGame(
                gameday_id=game.gameday_id,
                game_id=game.pk,
                date=game.gameday.date,
                start=game.scheduled,
                home=team_display_label(home),
                away=team_display_label(away),
                location=game.gameday.address or "",
                url=UrlService.build_absolute_url(
                    LIVETICKER_V2_GAME,
                    {"gameday_id": game.gameday_id, "game_id": game.pk},
                ),
                gameday_url=UrlService.build_absolute_url(
                    LEAGUE_GAMEDAY_DETAIL, {"pk": game.gameday_id}
                ),
                cancelled=bool(
                    notice is not None and notice.kind == GamedayNotice.KIND_CANCEL
                ),
            )
        )
    return events
