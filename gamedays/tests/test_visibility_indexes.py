"""EXPLAIN of the five busiest visibility querysets (RBAC R5-5, R11/R54).

The composite indexes ``Gameday(league, status, date)`` and the
``SeasonLeagueTeam.teams`` through-table index exist for the queries below.
This test prints every plan and asserts the two new indexes are usable:

- the through-table index is picked by SQLite for the roster team lookup;
- the Gameday index is picked for a direct league+status lookup.

The full draft rule is an OR over league, author and status; SQLite keeps the
existing ``date`` index for it to satisfy ``ORDER BY date, name`` (the plan is
printed below), so its index-choice assertion is on the direct shape. On
MariaDB only the plan is recorded: the agent containers have no MariaDB, so an
index-choice assertion there would be a guess.

The five querysets, with their shapes:

1. gameday list   ``Gameday`` filtered by the draft rule (status/author/league)
                  and ordered by date: ``league_id IN (...) AND status != DRAFT
                  OR author_id = ... ORDER BY date, name``.
2. games          ``Gameinfo`` joined to its gameday for the same rule.
3. progress       ``Gameday`` by date window, public draft rule (no league).
4. roster         the team set of a league, ``teams_currently_in(league)``: a
                  subquery over ``SeasonLeagueTeam`` and its through table. The
                  roster SQL itself is then a plain ``team_id IN (...)``.
5. signups        ``OfficialGamedaySignup`` joined to its gameday's league.
"""

import datetime

import pytest
from django.db import connection

from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON
from gamedays.models import Gameday, Gameinfo
from gamedays.service.draft_visibility import hide_drafts
from gamedays.service.season import teams_currently_in
from officials.models import OfficialGamedaySignup

GAMEDAY_INDEX = "gameday_league_status_date"
SLT_INDEX = "gamedays_slt_teams_team_slt"

# The table each plan must at least mention, so a broken queryset cannot pass
# by producing a plan for the wrong thing.
TABLES = {
    "gameday list": "gamedays_gameday",
    "games": "gamedays_gameinfo",
    "progress": "gamedays_gameday",
    "roster": "gamedays_seasonleagueteam",
    "signups": "officials_officialgamedaysignup",
}


@pytest.fixture
def world():
    w = World()
    w.la_a = w.user_with("la-a", preset="LEAGUE_ADMIN", league=w.a)
    set_rollout(league=w.a, area="visibility", mode=ON)
    return w


def querysets(world):
    """The five shapes, as the views build them."""
    actor = world.la_a
    today = datetime.date(2030, 5, 4)
    return {
        "gameday list": Gameday.objects.visible_to(actor).order_by("date", "name"),
        "games": hide_drafts(Gameinfo.objects.all(), actor, "gameday__"),
        "progress": hide_drafts(
            Gameday.objects.filter(
                date__gte=today - datetime.timedelta(days=7),
                date__lte=today + datetime.timedelta(days=14),
            ),
            actor,
            legacy_public=True,
        ),
        "roster": teams_currently_in(world.a),
        "signups": OfficialGamedaySignup.objects.visible_to(actor),
    }


def explain(queryset):
    """The database's plan for one queryset, as printable rows."""
    sql, params = queryset.query.sql_with_params()
    statement = "EXPLAIN QUERY PLAN " if connection.vendor == "sqlite" else "EXPLAIN "
    with connection.cursor() as cursor:
        cursor.execute(statement + sql, params)
        return [tuple(row) for row in cursor.fetchall()]


def plan_of(queryset):
    return "\n".join(str(row) for row in explain(queryset))


def sqlite_only():
    if connection.vendor != "sqlite":
        pytest.skip(f"index choice is only asserted on sqlite, not {connection.vendor}")


@pytest.mark.query_assertion_exempt(
    "EXPLAIN plans: the query count is the setup's, the plan is the property"
)
@pytest.mark.django_db
@pytest.mark.parametrize("name", list(TABLES))
def test_explain_is_recorded(name, world):
    plan = plan_of(querysets(world)[name])
    print(f"\nEXPLAIN {name}:\n{plan}")
    assert TABLES[name] in plan, plan


@pytest.mark.query_assertion_exempt(
    "EXPLAIN plans: the query count is the setup's, the plan is the property"
)
@pytest.mark.django_db
def test_the_roster_team_lookup_uses_the_through_table_index(world):
    """``teams_currently_in`` reads the through table by team: covering index."""
    sqlite_only()
    plan = plan_of(querysets(world)["roster"])
    assert SLT_INDEX in plan, plan


@pytest.mark.query_assertion_exempt(
    "EXPLAIN plans: the query count is the setup's, the plan is the property"
)
@pytest.mark.django_db
def test_the_gameday_composite_index_is_usable(world):
    """The exact column order serves a league+status filter on gameday."""
    sqlite_only()
    queryset = Gameday.objects.filter(
        league_id=world.a.pk, status=Gameday.STATUS_DRAFT
    ).order_by("date")
    plan = plan_of(queryset)
    assert GAMEDAY_INDEX in plan, plan
