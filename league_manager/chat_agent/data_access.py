"""Fixed, read-only, permission-scoped live data views for the chat copilot.

The model only classifies a question as ``app_data`` and supplies sanitized
keywords. This module owns every query shape: each public view resolves the
signed-in user's own team through the existing home-service resolution,
restricts the answer to that team's league/season memberships, selects explicit
fields, orders deterministically and caps the result at ``MAX_ROWS``.

The model never receives a database handle, a queryset or free choice of
fields; it only gets the bounded answer this module builds.
"""

import re

from functools import reduce

from django.db.models import Q
from django.utils import timezone

from gamedays.models import Gameday, Gameinfo, Gameresult, SeasonLeagueTeam
from gamedays.service.team_permission import PermissionHelper
from home.service.home_service import team_for_user
from league_table.api.standings import build_standings
from league_table.models import LeagueSeasonConfig
from passcheck.models import Playerlist

MAX_ROWS = 20

VIEW_TEAM = "team_roster"
VIEW_NEXT_GAMEDAY = "next_gameday"
VIEW_GAMES = "games_and_results"
VIEW_STANDINGS = "standings"

PUBLISHED_STATUSES = (
    Gameday.STATUS_PUBLISHED,
    Gameday.STATUS_IN_PROGRESS,
    Gameday.STATUS_COMPLETED,
)

NOT_AVAILABLE_REPLY = (
    "Für diese Datenfrage habe ich keine freigegebene Ansicht. Ich kann dir "
    "bei Fragen zu deinem Team, deinem nächsten Spieltag, Ergebnissen und "
    "Tabellen helfen. Sonst helfen dir die verlinkten Hilfethemen weiter."
)

# App-owned catalog. The model never adds a view; it can only cause one of
# these fixed shapes to run. Order matters: a more specific view wins.
VIEW_PATTERNS = (
    (
        VIEW_STANDINGS,
        (
            re.compile(
                r"\b(tabelle|tabellen|standings?|platzierungen?|rangliste)\b", re.I
            ),
        ),
    ),
    (
        VIEW_NEXT_GAMEDAY,
        (
            re.compile(
                r"\b(n(?:ä|ae)chst\w*|next)\b.*\b(spieltag|gameday|spiel)\b", re.I
            ),
            re.compile(r"\b(spieltag|gameday)\b.*\b(n(?:ä|ae)chst\w*|next)\b", re.I),
        ),
    ),
    (
        VIEW_GAMES,
        (
            re.compile(
                # Inflected verbs too ("wann spielt …"), but not "spieler".
                r"\b(spiel(?:e|en|t|st)?|games?|ergebnisse?|results?|scores?|resultate?)\b",
                re.I,
            ),
        ),
    ),
    (
        VIEW_TEAM,
        (
            re.compile(
                r"\b(team|mannschaft|kader|roster|spieler(?:innen)?|players?)\b", re.I
            ),
        ),
    ),
)

_GAMEDAY_FIELDS = (
    "pk",
    "name",
    "date",
    "start",
    "status",
    "league__name",
    "season__name",
)


def select_view(query):
    """Return the fixed view id for a question, or ``None`` when unsupported."""
    normalized = " ".join((query or "").lower().split())
    for view, patterns in VIEW_PATTERNS:
        if any(pattern.search(normalized) for pattern in patterns):
            return view
    return None


def _authorized_team(user):
    """Resolve the user's own team through the existing home-service rule."""
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    return team_for_user(user)


def _memberships(team):
    """The team's league/season scope, bounded and deterministically ordered."""
    return list(
        SeasonLeagueTeam.objects.filter(teams=team)
        .select_related("league", "season")
        .order_by("-season__pk", "league__name")
        .values(
            "league_id",
            "season_id",
            "league__name",
            "league__slug",
            "season__name",
            "season__slug",
        )[:MAX_ROWS]
    )


def _scope(memberships):
    """Gamedays in exactly the team's (league, season) pairs.

    Filtering league and season ids separately would also match the cross
    product: a league the team played last season, in this season.
    """
    return reduce(
        lambda left, right: left | right,
        (
            Q(league_id=membership["league_id"], season_id=membership["season_id"])
            for membership in memberships
        ),
    )


def _can_read_roster(user, team):
    """The existing team-manager rule, from its one implementation."""
    return PermissionHelper.manages_team(user, team)


def _visible_gamedays(user):
    """Published data for everyone; drafts only for their author or staff."""
    if user.is_staff:
        return Q()
    return Q(status__in=PUBLISHED_STATUSES) | Q(author=user)


def _label(value):
    return "" if value is None else str(value)


def _row(label, value=""):
    return {"label": label, "value": value}


def team_roster(user, today=None):
    """The signed-in user's own team; the roster only for its manager or staff.

    Other users linked to the team through a profile see the team summary but
    no roster rows (no names, jersey numbers or head count).
    """
    team = _authorized_team(user)
    if team is None:
        return None
    memberships = _memberships(team)
    if not _can_read_roster(user, team):
        return {
            "view": VIEW_TEAM,
            "title": "Dein Team",
            "summary": _team_summary(team, memberships),
            "rows": [],
        }
    players = list(
        Playerlist.objects.filter(team=team, left_on__isnull=True)
        .select_related("player__person")
        .order_by("jersey_number", "pk")
        .values(
            "jersey_number",
            "player__person__first_name",
            "player__person__last_name",
        )[:MAX_ROWS]
    )

    rows = []
    for player in players:
        jersey = player["jersey_number"]
        name = "{} {}".format(
            player["player__person__first_name"] or "",
            player["player__person__last_name"] or "",
        ).strip()
        rows.append(_row("#{}".format(jersey) if jersey is not None else "", name))
    return {
        "view": VIEW_TEAM,
        "title": "Dein Team",
        "summary": _team_summary(team, memberships),
        "rows": rows,
    }


def _team_summary(team, memberships):
    if not memberships:
        return team.description
    return "{} · {} · {}".format(
        team.description,
        memberships[0]["league__name"],
        memberships[0]["season__name"],
    )


def _team_games(gameday_pk, team):
    # next_gameday only selects gamedays the team plays on, so ``games`` is
    # never empty here.
    games = list(
        Gameinfo.objects.filter(gameday_id=gameday_pk, gameresult__team=team)
        .distinct()
        .order_by("scheduled", "field", "pk")
        .values("pk", "scheduled", "field")[:MAX_ROWS]
    )
    results = list(
        Gameresult.objects.filter(
            gameinfo_id__in=[game["pk"] for game in games],
            team__isnull=False,
        )
        .select_related("team")
        .order_by("gameinfo_id", "isHome", "pk")
        .values("gameinfo_id", "team_id", "team__description")
    )
    opponents = {}
    for result in results:
        if result["team_id"] != team.pk:
            opponents[result["gameinfo_id"]] = result["team__description"]

    rows = []
    for game in games:
        opponent = opponents.get(game["pk"], "?")
        rows.append(
            _row(
                "{} · Feld {}".format(
                    game["scheduled"].strftime("%H:%M"), game["field"]
                ),
                "gegen {}".format(opponent),
            )
        )
    return rows


def next_gameday(user, today=None):
    """The user's next gameday in their authorized league/season scope."""
    team = _authorized_team(user)
    if team is None:
        return None
    memberships = _memberships(team)
    if not memberships:
        return None
    day = today or timezone.localdate()
    gameday = (
        Gameday.objects.filter(_scope(memberships), date__gte=day)
        # The team's next gameday: one it actually plays on.
        .filter(gameinfo__gameresult__team=team)
        .filter(_visible_gamedays(user))
        .distinct()
        .select_related("league", "season")
        .order_by("date", "start", "pk")
        .values(*_GAMEDAY_FIELDS)
        .first()
    )
    if gameday is None:
        return None

    return {
        "view": VIEW_NEXT_GAMEDAY,
        "title": "Nächster Spieltag",
        "summary": "{} · {} · {} · {}".format(
            gameday["name"],
            gameday["date"].strftime("%d.%m.%Y"),
            gameday["start"].strftime("%H:%M"),
            gameday["league__name"],
        ),
        "rows": _team_games(gameday["pk"], team),
    }


def _score(result):
    if result is None:
        return None
    if result["fh"] is None and result["sh"] is None:
        return None
    return (result["fh"] or 0) + (result["sh"] or 0)


def _matchup(home, away):
    home_name = home["team__description"] if home is not None else "?"
    away_name = away["team__description"] if away is not None else "?"
    home_score = _score(home)
    away_score = _score(away)
    if home_score is None or away_score is None:
        return "{} vs {}".format(home_name, away_name)
    return "{} {}:{} {}".format(home_name, home_score, away_score, away_name)


def _gameday_games(gameday_pk):
    games = list(
        Gameinfo.objects.filter(gameday_id=gameday_pk)
        .order_by("scheduled", "field", "pk")
        .values("pk", "scheduled", "field")[:MAX_ROWS]
    )
    if not games:
        return []

    results = list(
        Gameresult.objects.filter(gameinfo_id__in=[game["pk"] for game in games])
        .select_related("team")
        .order_by("gameinfo_id", "isHome", "pk")
        .values("gameinfo_id", "team__description", "fh", "sh", "pa", "isHome")
    )
    home_by_game = {}
    away_by_game = {}
    for result in results:
        target = home_by_game if result["isHome"] else away_by_game
        target[result["gameinfo_id"]] = result

    rows = []
    for game in games:
        matchup = _matchup(home_by_game.get(game["pk"]), away_by_game.get(game["pk"]))
        rows.append(
            _row(
                "{} · Feld {}".format(
                    game["scheduled"].strftime("%H:%M"), game["field"]
                ),
                matchup,
            )
        )
    return rows


def games_and_results(user, today=None):
    """Today's/next games and recent results in the authorized scope.

    League-wide on purpose: the next (or last) gameday of the team's league
    and season, whether or not the team plays on it. ``next_gameday`` is the
    team's own view.
    """
    team = _authorized_team(user)
    if team is None:
        return None
    memberships = _memberships(team)
    if not memberships:
        return None
    day = today or timezone.localdate()
    base = Gameday.objects.filter(_scope(memberships)).filter(_visible_gamedays(user))
    gameday = (
        base.filter(date__gte=day)
        .order_by("date", "start", "pk")
        .values(*_GAMEDAY_FIELDS)
        .first()
    )
    if gameday is None:
        gameday = (
            base.filter(date__lt=day)
            .order_by("-date", "-start", "-pk")
            .values(*_GAMEDAY_FIELDS)
            .first()
        )
    if gameday is None:
        return None

    return {
        "view": VIEW_GAMES,
        "title": "Spiele und Ergebnisse",
        "summary": "{} · {} · {}".format(
            gameday["name"],
            gameday["date"].strftime("%d.%m.%Y"),
            gameday["league__name"],
        ),
        "rows": _gameday_games(gameday["pk"]),
    }


def _chosen_membership(memberships, league_slug, season_slug):
    if league_slug is None or season_slug is None:
        return memberships[0]
    for membership in memberships:
        if (
            membership["league__slug"] == league_slug
            and membership["season__slug"] == season_slug
        ):
            return membership
    return None


def standings(user, today=None, league_slug=None, season_slug=None):
    """One league/season table computed by the existing LeagueTableService."""
    team = _authorized_team(user)
    if team is None:
        return None
    memberships = _memberships(team)
    if not memberships:
        return None
    membership = _chosen_membership(memberships, league_slug, season_slug)
    if membership is None:
        return None
    config = (
        LeagueSeasonConfig.objects.select_related("league", "season")
        .filter(
            league_id=membership["league_id"],
            season_id=membership["season_id"],
        )
        .first()
    )
    if config is None or config.ruleset is None:
        return None

    table = build_standings([config])[0]
    rows = []
    for row in table["rows"][:MAX_ROWS]:
        rows.append(
            _row(
                "{}. {}".format(
                    _label(row.get("rank")), row.get("team__description", "")
                ),
                "{} Spiele · {} Punkte".format(
                    _label(row.get("games_played")), _label(row.get("win_points"))
                ),
            )
        )
    summary = "{} · {}".format(membership["league__name"], membership["season__name"])
    if not rows:
        summary = "{} · noch keine Tabelle".format(summary)
    return {
        "view": VIEW_STANDINGS,
        "title": "Tabelle",
        "summary": summary,
        "rows": rows,
    }


_RUNNERS = {
    VIEW_TEAM: team_roster,
    VIEW_NEXT_GAMEDAY: next_gameday,
    VIEW_GAMES: games_and_results,
    VIEW_STANDINGS: standings,
}


def _answer_from_data(data):
    lines = [data["summary"]]
    lines.extend(
        "{} {}".format(row["label"], row["value"]).strip() for row in data["rows"]
    )
    return {
        "intent": "app_data",
        "action": "data",
        "view": data["view"],
        "title": data["title"],
        "reply": "\n".join(line for line in lines if line),
        "login_url": None,
        "topic_slug": None,
        "suggestions": [],
        "data": data,
    }


def answer_for_query(user, query, today=None):
    """Run one fixed view, or return ``None`` for a question outside the catalog."""
    view = select_view(query)
    if view is None:
        return None
    data = _RUNNERS[view](user, today=today)
    if data is None:
        return None
    return _answer_from_data(data)


def unavailable_answer(user, query):
    """Deterministic fallback: say so and offer the matching help topics."""
    from league_manager.chat_agent.help_tools import search_help_topics

    return {
        "intent": "app_data",
        "action": "not_available",
        "reply": NOT_AVAILABLE_REPLY,
        "login_url": None,
        "topic_slug": None,
        "suggestions": search_help_topics(query, user=user, limit=3),
    }
