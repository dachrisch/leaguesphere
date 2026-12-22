"""F4: the jersey-only result card as a deterministic 1200x630 PNG.

The card is a share image, not a report: team short names, the score (or a
pre-start placeholder), one status line and the gameday/league context. It is
built from the whitelisted fields of :class:`ResultCard` only, so player names,
pass numbers and event details have no path into the image by construction.

Determinism matters: the same game state must produce the same bytes, because
the HTTP ETag is the only thing telling a chat app that its cached preview is
stale. No timestamps or random values are drawn.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from django.db.models import Max

from gamedays.models import Gameinfo, Gameresult, Team, TeamLog
from gamedays.service.draft_visibility import hide_drafts
from gamedays.service.fan_display import resolve_fan_displays

CARD_WIDTH = 1200
CARD_HEIGHT = 630

#: Fonts are bundled next to the app's other statics (Apache-2.0 Open Sans):
#: a deploy must not depend on the container image having system fonts.
FONT_DIR = Path(__file__).resolve().parents[1] / "static" / "liveticker" / "fonts"
DISPLAY_FONT = "OpenSans-CondensedBold.ttf"
STRONG_FONT = "OpenSans-SemiBold.ttf"
BODY_FONT = "OpenSans-Regular.ttf"

BACKGROUND = "#1f2933"
PANEL = "#26313a"
TEXT = "#f3f5f7"
MUTED = "#9aa7b1"
LINE = "#3a4753"
LIVE = "#e5484d"

#: Statuses of a game that has not left the kickoff state. Anything else
#: means the game is running (the card never shows an unknown word as kickoff).
SCHEDULED_STATUSES = (Gameinfo.STATUS_PUBLISHED, Gameinfo.STATUS_DRAFT, "")


@dataclass(frozen=True)
class ResultCard:
    """Everything the card may show; nothing here is player-specific."""

    home: str
    away: str
    home_score: int | None
    away_score: int | None
    status: str
    gameday: str
    date: dt.date
    league: str
    location: str = ""


@dataclass(frozen=True)
class ResultCardState:
    """The game behind one card request (``None`` = 404) and its validators."""

    game: Gameinfo | None
    etag: str
    last_modified: dt.datetime | None


def result_card_state(game_id: int, user) -> ResultCardState:
    """Resolve the card's game and the validators over everything it draws.

    Draft hiding is the ticker's own rule (``hide_drafts`` for the gameday and
    the game's own ``DRAFT`` status), so the card can never show a game the
    ticker API hides. The versions cover the game row, its gameday, its
    results, its last event and its teams: a score, a status flip, an undo or
    a reschedule each change at least one of them. The scope names are folded
    in too, because a league rename has no timestamp of its own.
    """
    game = (
        hide_drafts(Gameinfo.objects.filter(pk=game_id), user, "gameday__")
        .exclude(status=Gameinfo.STATUS_DRAFT)
        .select_related("gameday__league")
        .first()
    )
    if game is None:
        return ResultCardState(game=None, etag='"missing"', last_modified=None)
    latest_result = Gameresult.objects.filter(gameinfo=game).aggregate(
        latest=Max("updated_at")
    )["latest"]
    latest_event = TeamLog.objects.filter(gameinfo=game).aggregate(
        latest=Max("updated_at")
    )["latest"]
    latest_team = Team.objects.filter(gameresult__gameinfo=game).aggregate(
        latest=Max("updated_at"), latest_club=Max("club__updated_at")
    )
    versions = [
        version
        for version in (
            game.updated_at,
            game.gameday.updated_at,
            latest_result,
            latest_event,
            latest_team["latest"],
            latest_team["latest_club"],
        )
        if version is not None
    ]
    signature = ":".join(
        [
            *[str(version) for version in versions],
            game.gameday.league.name,
            game.gameday.name,
        ]
    )
    return ResultCardState(
        game=game,
        etag=f'"{hashlib.md5(signature.encode()).hexdigest()}"',
        last_modified=max(versions),
    )


def _total(result) -> int | None:
    """A side's score, or ``None`` before any half was entered."""
    if result is None or (result.fh is None and result.sh is None):
        return None
    return (result.fh or 0) + (result.sh or 0)


def _team_name(result, displays=None) -> str:
    if result is None or result.team is None:
        # Unresolved bracket slot: the ticker shows a designer placeholder
        # name, the card stays neutral rather than leaking one.
        return "TBD"
    if displays is not None and result.team_id in displays:
        return displays[result.team_id].full_name
    return result.team.fan_display_name


def game_status(game: Gameinfo) -> str:
    """The one status line: ``LIVE``, ``Endstand`` or the kickoff time.

    The state fields win over the stored status string: a game is finished
    when it has an end time, live when it has a start time. Only when both are
    empty does the status decide -- anything outside the scheduled states
    means the game left the kickoff state, even if a client worded it
    differently. The exact German strings are never trusted for liveness.
    """
    if game.gameFinished is not None or game.status == Gameinfo.STATUS_COMPLETED:
        return "Endstand"
    if game.gameStarted is not None:
        return "LIVE"
    if game.status not in SCHEDULED_STATUSES:
        return "LIVE"
    return f"Anstoß {game.scheduled.strftime('%H:%M')}"


def card_from_game(game: Gameinfo) -> ResultCard:
    """Project one game onto the card's whitelisted fields."""
    results = list(game.gameresult_set.select_related("team", "team__club"))
    home = next((r for r in results if r.isHome), None)
    away = next((r for r in results if not r.isHome), None)
    displays = resolve_fan_displays(
        [r.team for r in (home, away) if r is not None and r.team is not None]
    )
    return ResultCard(
        home=_team_name(home, displays),
        away=_team_name(away, displays),
        home_score=_total(home),
        away_score=_total(away),
        status=game_status(game),
        gameday=game.gameday.name,
        date=game.gameday.date,
        league=game.gameday.league.name,
        location=game.gameday.address or "",
    )


@lru_cache(maxsize=16)
def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / name), size)


def _fit_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    name: str,
    max_size: int,
    max_width: int,
    min_size: int = 32,
) -> tuple[str, ImageFont.FreeTypeFont]:
    """The largest font size that fits, ellipsizing at the minimum size."""
    size = max_size
    while size > min_size:
        font = _font(name, size)
        if draw.textlength(text, font=font) <= max_width:
            return text, font
        size -= 4
    font = _font(name, min_size)
    trimmed = text
    while trimmed and draw.textlength(trimmed + "…", font=font) > max_width:
        trimmed = trimmed[:-1]
    return trimmed + "…", font


def _score_line(card: ResultCard) -> str:
    if card.home_score is None and card.away_score is None:
        return "vs"
    home = "–" if card.home_score is None else str(card.home_score)
    away = "–" if card.away_score is None else str(card.away_score)
    return f"{home} : {away}"


def render_result_card(card: ResultCard) -> bytes:
    """The PNG bytes of ``card``; same input, same output."""
    image = Image.new("RGB", (CARD_WIDTH, CARD_HEIGHT), BACKGROUND)
    draw = ImageDraw.Draw(image)

    # Frame: a live-red top edge and two hairlines separating header/footer.
    draw.rectangle((0, 0, CARD_WIDTH, 8), fill=LIVE)
    draw.line((64, 104, CARD_WIDTH - 64, 104), fill=LINE, width=2)
    draw.line(
        (64, CARD_HEIGHT - 96, CARD_WIDTH - 64, CARD_HEIGHT - 96), fill=LINE, width=2
    )

    # Header: league left, gameday and date right.
    draw.text(
        (64, 60),
        card.league.upper(),
        font=_font(BODY_FONT, 26),
        fill=MUTED,
        anchor="lm",
    )
    header = f"{card.gameday} · {card.date:%d.%m.%Y}"
    _, header_font = _fit_text(draw, header, BODY_FONT, 26, 620, min_size=16)
    draw.text(
        (CARD_WIDTH - 64, 60),
        header,
        font=header_font,
        fill=MUTED,
        anchor="rm",
    )

    # Match line: home name, score, away name.
    home, home_font = _fit_text(draw, card.home, DISPLAY_FONT, 88, 360)
    away, away_font = _fit_text(draw, card.away, DISPLAY_FONT, 88, 360)
    draw.text((250, 300), home, font=home_font, fill=TEXT, anchor="mm")
    draw.text(
        (600, 300),
        _score_line(card),
        font=_font(DISPLAY_FONT, 120),
        fill=TEXT,
        anchor="mm",
    )
    draw.text((950, 300), away, font=away_font, fill=TEXT, anchor="mm")

    # Status pill.
    status_font = _font(STRONG_FONT, 30)
    width = draw.textlength(card.status, font=status_font) + 64
    left = 600 - width / 2
    draw.rounded_rectangle(
        (left, 430, left + width, 486),
        radius=28,
        fill=LIVE if card.status == "LIVE" else PANEL,
        outline=LIVE if card.status == "LIVE" else LINE,
        width=2,
    )
    draw.text(
        (600, 458),
        card.status,
        font=status_font,
        fill=TEXT,
        anchor="mm",
    )

    # Footer: identity left, venue right when the gameday has an address.
    draw.text(
        (64, CARD_HEIGHT - 52),
        "LeagueSphere · Liveticker",
        font=_font(BODY_FONT, 22),
        fill=MUTED,
        anchor="lm",
    )
    if card.location:
        location, location_font = _fit_text(
            draw, card.location, BODY_FONT, 22, 620, min_size=14
        )
        draw.text(
            (CARD_WIDTH - 64, CARD_HEIGHT - 52),
            location,
            font=location_font,
            fill=MUTED,
            anchor="rm",
        )

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
