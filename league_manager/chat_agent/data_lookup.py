from datetime import date

from django.urls import reverse

from gamedays.constants import LEAGUE_GAMEDAY_DETAIL
from gamedays.models import Gameday
from home.service.home_service import team_for_user

MAX_ROWS = 3


def _result(intent, message, data):
    return {
        "intent": intent,
        "action": "data_lookup",
        "reply": message,
        "login_url": None,
        "topic_slug": None,
        "suggestions": [],
        "data": data,
    }


def lookup_app_data(user, message, *, today=None):
    """Answer one of three fixed app-data shapes for the user's own team."""
    today = today or date.today()
    normalized = " ".join(message.lower().split())
    team_request = any(
        phrase in normalized
        for phrase in (
            "my team",
            "our team",
            "mein team",
            "meine mannschaft",
            "unsere mannschaft",
        )
    )
    today_request = "today" in normalized or "heute" in normalized
    next_gameday_request = any(
        phrase in normalized
        for phrase in (
            "next gameday",
            "next game",
            "upcoming gameday",
            "nächste spieltag",
            "nächster spieltag",
            "kommende spieltag",
            "kommender spieltag",
        )
    )
    if not team_request and not today_request and not next_gameday_request:
        return _result("app_data", "Dazu liegen keine passenden Kontodaten vor.", {})

    team = team_for_user(user)
    if team is None:
        return _result("app_data", "Deinem Konto ist kein Team zugeordnet.", {})

    if team_request:
        return _result(
            "app_data",
            f"Dein Team ist {team.description}.",
            {
                "team": {
                    "name": team.description,
                    "url": reverse("teammanager"),
                }
            },
        )

    if today_request:
        rows = list(
            team.gameresult_set.filter(gameinfo__gameday__date=today)
            .select_related("gameinfo__gameday", "gameinfo__gameday__league")
            .order_by("gameinfo__scheduled", "gameinfo_id")
            .values(
                "gameinfo__gameday__name",
                "gameinfo__gameday_id",
                "gameinfo__gameday__date",
                "gameinfo__gameday__league__name",
                "gameinfo__scheduled",
                "fh",
                "sh",
                "pa",
                "isHome",
            )[:MAX_ROWS]
        )
        games = [
            {
                "gameday": row["gameinfo__gameday__name"],
                "date": row["gameinfo__gameday__date"].isoformat(),
                "league": row["gameinfo__gameday__league__name"],
                "scheduled": row["gameinfo__scheduled"].strftime("%H:%M"),
                "score": (
                    (row["fh"] or 0) + (row["sh"] or 0)
                    if row["fh"] is not None or row["sh"] is not None
                    else None
                ),
                "opponent_score": row["pa"],
                "home": row["isHome"],
                "url": reverse(
                    LEAGUE_GAMEDAY_DETAIL,
                    kwargs={"pk": row["gameinfo__gameday_id"]},
                ),
            }
            for row in rows
        ]
        return _result("app_data", "Die Spiele deines Teams heute:", {"games": games})

    rows = list(
        Gameday.objects.filter(
            date__gte=today,
            season__seasonleagueteam__teams=team,
            gameinfo__gameresult__team=team,
        )
        .exclude(status=Gameday.STATUS_DRAFT)
        .select_related("league", "season")
        .order_by("date", "start", "pk")
        .values("pk", "name", "date", "start", "league__name", "season__name")
        .distinct()[:MAX_ROWS]
    )
    gamedays = [
        {
            "name": row["name"],
            "date": row["date"].isoformat(),
            "start": row["start"].strftime("%H:%M"),
            "league": row["league__name"],
            "season": row["season__name"],
            "url": reverse(LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": row["pk"]}),
        }
        for row in rows
    ]
    return _result(
        "app_data",
        (
            "Der nächste Spieltag deines Teams:"
            if gamedays
            else "Für dein Team ist kein kommender Spieltag veröffentlicht."
        ),
        {"gamedays": gamedays},
    )
