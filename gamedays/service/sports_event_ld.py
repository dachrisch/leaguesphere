"""SportsEvent JSON-LD for the public game detail page (#3267 fan display)."""

import json
from datetime import datetime, timedelta

from django.templatetags.static import static
from django.urls import reverse
from django.utils.translation import gettext as _

from gamedays.constants import LEAGUE_GAMEDAY_GAME_DETAIL
from gamedays.models import Gameinfo, Gameresult
from gamedays.service.fan_display import resolve_fan_displays

# Games have no stored duration; used to derive an estimated endDate for the
# JSON-LD payload (matches ScheduleManager.DEFAULT_GAME_LENGTH).
DEFAULT_EVENT_DURATION_MINUTES = 70


def build_sports_event_ld(request, gameinfo, info: dict) -> str:
    """SportsEvent JSON-LD so AI agents (and Google's Events rich result) can
    cite location, teams, status and score."""
    gameday = gameinfo.gameday
    event_status = (
        "https://schema.org/EventPassed"
        if gameinfo.status == Gameinfo.STATUS_COMPLETED
        else "https://schema.org/EventScheduled"
    )
    scores = {}
    results = list(
        Gameresult.objects.filter(gameinfo=gameinfo).select_related(
            "team", "team__club"
        )
    )
    displays = resolve_fan_displays(
        [result.team for result in results if result.team is not None]
    )
    for result in results:
        if result.team is None:
            continue
        side = "homeTeam" if result.isHome else "awayTeam"
        scores[side] = {
            "@type": "SportsTeam",
            "name": displays[result.team.pk].full_name,
            "score": (result.fh or 0) + (result.sh or 0),
        }

    start = datetime.combine(gameday.date, gameinfo.scheduled)
    end = start + timedelta(minutes=DEFAULT_EVENT_DURATION_MINUTES)
    game_url = request.build_absolute_uri(
        reverse(
            LEAGUE_GAMEDAY_GAME_DETAIL,
            kwargs={"gameday_pk": gameday.pk, "pk": gameinfo.pk},
        )
    )

    payload = {
        "@context": "https://schema.org",
        "@type": "SportsEvent",
        "name": f"{info['home_team']} vs. {info['away_team']}",
        "description": _("gamedays.views.sports_event_description")
        % {
            "home": info["home_team"],
            "away": info["away_team"],
            "league": gameday.league.name,
            "date": gameday.date.strftime("%d.%m.%Y"),
        },
        "sport": "American Flag Football",
        "eventStatus": event_status,
        "startDate": f"{start.date().isoformat()}T{start.strftime('%H:%M')}:00Z",
        "endDate": f"{end.date().isoformat()}T{end.strftime('%H:%M')}:00Z",
        "organizer": {
            "@type": "Organization",
            "name": gameday.league.name,
        },
        "offers": {
            "@type": "Offer",
            "url": game_url,
            "price": "0",
            "priceCurrency": "EUR",
            "availability": "https://schema.org/InStock",
        },
        "image": request.build_absolute_uri(
            static("teammanager/icons/football-og.jpg")
        ),
        "speakable": {
            "@type": "SpeakableSpecification",
            "cssSelector": ["h1"],
        },
    }
    if gameday.address:
        payload["location"] = {
            "@type": "Place",
            "name": gameday.name,
            "address": gameday.address,
        }
    payload.update(
        {
            side: team
            for side, team in scores.items()
            if side in ("homeTeam", "awayTeam")
        }
    )
    payload["performer"] = [
        {"@type": "SportsTeam", "name": team["name"]} for team in scores.values()
    ]
    # Embedded raw in a <script> tag, so a name containing "</script>"
    # would close it early. Escape what json_script() escapes.
    return json.dumps(payload).translate(
        {ord("<"): "\\u003C", ord(">"): "\\u003E", ord("&"): "\\u0026"}
    )
