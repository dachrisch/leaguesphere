"""Characterization pins for the home page context assembly.

The N4 BE4 extraction turns the four role sections into card providers behind
an ordered registry. These tests pin the context shape, the card order and the
query counts per role, plus the "query count stays flat as the league grows"
rule from the module guide.
"""

from datetime import date, timedelta

import pytest

from gamedays.models import Gameresult, SeasonLeagueTeam
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    LeagueFactory,
    SeasonFactory,
    TeamFactory,
    UserFactory,
)
from home.service.home_service import build_context
from officials.tests.setup_factories.factories_officials import OfficialFactory

TODAY = date(2026, 5, 21)

TEAM_KEYS = [
    "avatar",
    "cards",
    "context_text",
    "date_text",
    "display_name",
    "greeting",
    "heading",
    "league_links",
    "role",
    "role_text",
    "sections",
    "team",
    "today",
]
ROLE_KEYS_WITHOUT_TEAM = [
    "avatar",
    "cards",
    "context_text",
    "date_text",
    "display_name",
    "greeting",
    "heading",
    "league_links",
    "role",
    "role_text",
    "sections",
    "today",
]

Q_TEAM_UPCOMING = 13  # + the rollout rows (R3-9)
Q_TEAM_BREAK = 8  # + the rollout rows (R3-9)
Q_OFFICIAL = 7  # + the rollout rows (R3-9)
Q_STAFF = 11  # + the rollout rows (R3-9)
Q_GUEST = 3  # + the rollout rows (R3-9)


def _team_in_league(name="dragons", description="Zenith Dragons"):
    team = TeamFactory(name=name, description=description)
    season = SeasonFactory(name="2025/2026")
    league = LeagueFactory(name="Premier Division")
    SeasonLeagueTeam.objects.create(season=season, league=league).teams.add(team)
    return team, season, league


def _gameday(team, season, league, day, opponents=1):
    gameday = GamedayFactory(
        season=season, league=league, date=day, name=f"Spieltag {day.day}"
    )
    for index in range(opponents):
        opponent = TeamFactory(
            name=f"opponent{index}", description=f"Solar Panthers {index}"
        )
        game = GameinfoFactory(gameday=gameday, field=index + 1, scheduled="10:00")
        Gameresult.objects.create(
            gameinfo=game, team=team, fh=20, sh=20, pa=34, isHome=True
        )
        Gameresult.objects.create(gameinfo=game, team=opponent, fh=20, sh=14, pa=40)
    return gameday


def _manager(team, username="manager"):
    user = UserFactory(is_staff=False, username=username)
    user.userprofile_set.create(team=team)
    return user


@pytest.mark.django_db
class TestContextShape:
    def test_team_context_keys(self):
        team, season, league = _team_in_league()
        _gameday(team, season, league, TODAY + timedelta(days=4))

        context = build_context(_manager(team), today=TODAY)

        assert sorted(context) == TEAM_KEYS
        assert context["role"] == "team"
        assert context["team"] == team

    def test_official_context_keys(self):
        official = OfficialFactory(team=TeamFactory(name="ref-team"))
        user = UserFactory(is_staff=False, username="referee")

        context = build_context(user, official_id=official.pk, today=TODAY)

        assert sorted(context) == sorted(ROLE_KEYS_WITHOUT_TEAM + ["official"])
        assert context["role"] == "official"

    def test_official_context_with_a_missing_official_falls_back_to_guest(self):
        user = UserFactory(is_staff=False, username="ghost-ref")

        context = build_context(user, official_id=999999, today=TODAY)

        assert context["role"] == "official"
        assert [card["key"] for card in context["cards"]] == ["guest"]

    def test_staff_context_keys(self):
        team, season, league = _team_in_league()
        _gameday(team, season, league, TODAY - timedelta(days=40))
        user = UserFactory(username="staff", is_staff=True)

        context = build_context(user, today=TODAY)

        assert sorted(context) == ROLE_KEYS_WITHOUT_TEAM
        assert context["role"] == "staff"

    def test_guest_context_keys(self):
        user = UserFactory(is_staff=False, username="visitor")

        context = build_context(user, today=TODAY)

        assert sorted(context) == ROLE_KEYS_WITHOUT_TEAM
        assert context["role"] == "guest"


@pytest.mark.django_db
class TestCardOrder:
    def test_team_with_upcoming_gameday_card_order(self):
        team, season, league = _team_in_league()
        _gameday(team, season, league, TODAY + timedelta(days=4))

        context = build_context(_manager(team), today=TODAY)

        assert [card["key"] for card in context["cards"]] == [
            "next_gameday",
            "roster_checks",
            "officials_ready",
        ]

    def test_team_season_break_card_order(self):
        team, season, league = _team_in_league()
        _gameday(team, season, league, TODAY - timedelta(days=40))

        context = build_context(_manager(team), today=TODAY)

        assert [card["key"] for card in context["cards"]] == [
            "season_break",
            "last_gameday",
        ]

    def test_official_card_order(self):
        official = OfficialFactory(team=TeamFactory(name="ref-team"))
        user = UserFactory(is_staff=False, username="referee")

        context = build_context(user, official_id=official.pk, today=TODAY)

        assert [card["key"] for card in context["cards"]] == [
            "official_signup",
            "official_licence",
        ]

    def test_staff_card_order_with_upcoming_gameday(self):
        team, season, league = _team_in_league()
        _gameday(team, season, league, TODAY + timedelta(days=4))
        user = UserFactory(username="staff", is_staff=True)

        context = build_context(user, today=TODAY)

        assert [card["key"] for card in context["cards"]] == [
            "staff_readiness",
            "staff_review",
        ]

    def test_guest_card_order(self):
        user = UserFactory(is_staff=False, username="visitor")

        context = build_context(user, today=TODAY)

        assert [card["key"] for card in context["cards"]] == ["guest"]


@pytest.mark.django_db
class TestQueryCounts:
    def test_team_with_upcoming_gameday(self, django_assert_num_queries):
        team, season, league = _team_in_league()
        _gameday(team, season, league, TODAY + timedelta(days=4))
        user = _manager(team)

        with django_assert_num_queries(Q_TEAM_UPCOMING):
            build_context(user, today=TODAY)

    def test_team_without_upcoming_gameday(self, django_assert_num_queries):
        team, season, league = _team_in_league()
        _gameday(team, season, league, TODAY - timedelta(days=40))
        user = _manager(team)

        with django_assert_num_queries(Q_TEAM_BREAK):
            build_context(user, today=TODAY)

    def test_official_role(self, django_assert_num_queries):
        official = OfficialFactory(team=TeamFactory(name="ref-team"))
        user = UserFactory(is_staff=False, username="referee")

        with django_assert_num_queries(Q_OFFICIAL):
            build_context(user, official_id=official.pk, today=TODAY)

    def test_staff_role(self, django_assert_num_queries):
        team, season, league = _team_in_league()
        _gameday(team, season, league, TODAY - timedelta(days=40))
        user = UserFactory(username="staff", is_staff=True)

        with django_assert_num_queries(Q_STAFF):
            build_context(user, today=TODAY)

    def test_guest_role(self, django_assert_num_queries):
        user = UserFactory(is_staff=False, username="visitor")

        with django_assert_num_queries(Q_GUEST):
            build_context(user, today=TODAY)

    def test_team_query_count_does_not_grow_with_the_league(
        self, django_assert_num_queries
    ):
        team, season, league = _team_in_league()
        _gameday(team, season, league, TODAY + timedelta(days=4))
        membership = SeasonLeagueTeam.objects.get(season=season, league=league)
        for index in range(11):
            membership.teams.add(TeamFactory(name=f"extra{index}"))
        user = _manager(team)

        with django_assert_num_queries(Q_TEAM_UPCOMING):
            build_context(user, today=TODAY)
