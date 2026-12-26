"""passcheck implementations of gamedays hooks (Phase 1, #2537).

Registered from ``PasscheckConfig.ready()``.
"""

from __future__ import annotations

from collections import Counter

import pandas as pd
from django.db.models import F

from core.admin_links import admin_add_url
from gamedays.service import registry
from gamedays.models import Gameresult

from passcheck.models import EligibilityRule, PasscheckVerification

STAFF_COLUMNS = {
    "created_at": "Zeitpunkt",
    "official_name": "Schiedsrichter",
    "user__username": "Account",
    "team__description": "Team",
    "note": "Notiz",
}


def staff_passcheck_details(gameday_id):
    frame = pd.DataFrame(
        PasscheckVerification.objects.filter(gameday_id=gameday_id).values(
            *STAFF_COLUMNS
        )
    )
    if frame.empty:
        return pd.DataFrame([], columns=STAFF_COLUMNS.values())
    frame["created_at"] = frame.created_at.dt.strftime("%Y-%m-%d %H:%M:%S")
    frame["note"] = frame.note.apply(lambda value: value.replace("\n", "</br>"))
    return frame.rename(columns=STAFF_COLUMNS)


def annotate_passcheck(games, gameday_id):
    game_ids = [game["id"] for game in games]
    team_by_result = {
        str(result_id): team_id
        for result_id, team_id in Gameresult.objects.filter(
            gameinfo_id__in=game_ids
        ).values_list("id", "team_id")
    }
    verified = set(
        PasscheckVerification.objects.filter(gameday_id=gameday_id).values_list(
            "team_id", flat=True
        )
    )
    for game in games:
        home = team_by_result.get(str(game.get("id_home", "")))
        away = team_by_result.get(str(game.get("id_away", "")))
        game["passcheck"] = home in verified and away in verified


def verified_team_ids(gameday_id, team_ids=None):
    """Verified teams for a gameday; ``team_ids=None`` means no team filter."""
    queryset = PasscheckVerification.objects.filter(gameday_id=gameday_id)
    if team_ids is not None:
        queryset = queryset.filter(team_id__in=team_ids)
    return set(queryset.values_list("team_id", flat=True))


def eligibility_rule_gaps(request, leagues):
    """Leagues without exactly one rule that is eligible in the league itself.

    That is what ``EligibilityValidator`` looks up; anything else is refused at
    the field (``EligibilityNotConfigured``). A second rule makes it worse, so
    a league with several gets no "add" link.
    """
    rules = Counter(
        EligibilityRule.objects.filter(
            league__in=leagues, eligible_in=F("league")
        ).values_list("league_id", flat=True)
    )
    return {
        league.pk: (
            ""
            if rules[league.pk]
            else admin_add_url(
                request, EligibilityRule, league=league.pk, eligible_in=league.pk
            )
        )
        for league in leagues
        if rules[league.pk] != 1
    }


def register():
    for name, implementation in (
        ("annotate_passcheck", annotate_passcheck),
        ("verified_team_ids", verified_team_ids),
        ("eligibility_rule_gaps", eligibility_rule_gaps),
        ("staff_passcheck_details", staff_passcheck_details),
    ):
        registry.register(name, implementation, "passcheck")
