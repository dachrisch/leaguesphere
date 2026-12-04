"""Branch coverage for the moved home helpers.

The BE4 split moved the pure builders and the role query code into new modules;
these tests hit the helper branches directly so every moved function keeps 100%
branch coverage.
"""

from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from gamedays.models import Gameresult, Gameinfo, GameOfficial
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    LeagueFactory,
    SeasonFactory,
    TeamFactory,
    UserFactory,
)
from gamedays.models import Association, SeasonLeagueTeam
from home.service.cards import builders
from home.service.cards import providers
from home.service.home_service import build_context
from officials.models import OfficialGamedaySignup, OfficialLicenseHistory
from officials.tests.setup_factories.factories_officials import (
    OfficialFactory,
    OfficialLicenseFactory,
)

TODAY = date(2026, 5, 21)


class TestBuilderBranches:
    def test_countdown_every_bucket(self):
        assert builders._countdown(TODAY, TODAY) == "heute"
        assert builders._countdown(TODAY + timedelta(days=1), TODAY) == "in 1 Tag"
        assert builders._countdown(TODAY + timedelta(days=3), TODAY) == "in 3 Tagen"
        assert builders._countdown(TODAY - timedelta(days=2), TODAY) == ("vor 2 Tagen")

    def test_gameday_label_variants(self):
        day = date(2026, 10, 16)
        assert builders._gameday_label("Gameday on 16.10.2026", day) == "16.10.2026"
        assert builders._gameday_label("Finale", day) == "Finale · 16.10.2026"
        assert builders._gameday_label(None, day) == "16.10.2026"

    def test_ago_variants(self):
        assert builders._ago(0) == "heute"
        assert builders._ago(1) == "vor 1 Tag"
        assert builders._ago(9) == "vor 1 Woche"


class TestDesignerUrlBranches:
    def test_each_parameter_combination(self):
        base = providers.designer_url()
        assert base == providers.reverse(providers.DESIGNER_URL_NAME)
        assert "season=7" in providers.designer_url(season_id=7)
        assert "league=9" in providers.designer_url(league_id=9)
        both = providers.designer_url(season_id=7, league_id=9)
        assert "season=7" in both and "league=9" in both


class TestScoreHelperBranches:
    def test_score_of(self):
        class _Result:
            def __init__(self, fh, sh):
                self.fh = fh
                self.sh = sh

        assert providers._score_of(_Result(None, None)) is None
        assert providers._score_of(_Result(3, None)) == 3
        assert providers._score_of(_Result(None, 4)) == 4
        assert providers._score_of(_Result(3, 4)) == 7


class TestRankOfBranches:
    def test_none_and_empty_tables(self):
        assert providers._rank_of(None, 1) is None

        empty = pd.DataFrame()
        assert providers._rank_of(empty, 1) is None

    def test_missing_team_and_bad_rank(self):
        table = pd.DataFrame([{"team_id": 1, "rank": 2}])
        assert providers._rank_of(table, 999) is None

        bad = pd.DataFrame([{"team_id": 1, "rank": "x"}])
        assert providers._rank_of(bad, 1) is None

        good = pd.DataFrame([{"team_id": 1, "rank": "3"}])
        assert providers._rank_of(good, 1) == 3


@pytest.mark.django_db
class TestTableDeltaBranches:
    def test_no_memberships_is_none(self):
        assert providers._table_delta(TeamFactory(), [], TODAY) is None


@pytest.mark.django_db
class TestPreviousScoresBranches:
    def test_skips_missing_opponent_unscored_and_duplicate_games(
        self, django_assert_num_queries
    ):
        team = TeamFactory(name="ours", description="Ours")
        opponent = TeamFactory(name="theirs", description="Theirs")
        season = SeasonFactory(name="2025/2026")
        league = LeagueFactory(name="L")

        # A game with no opponent row at all.
        solo_gameday = GamedayFactory(
            season=season, league=league, date=TODAY - timedelta(days=30)
        )
        solo_game = GameinfoFactory(gameday=solo_gameday)
        Gameresult.objects.create(gameinfo=solo_game, team=team, fh=1, sh=1, pa=2)

        # A game with an opponent, but no own score yet.
        unscored_gameday = GamedayFactory(
            season=season, league=league, date=TODAY - timedelta(days=20)
        )
        unscored_game = GameinfoFactory(gameday=unscored_gameday)
        Gameresult.objects.create(
            gameinfo=unscored_game, team=team, fh=None, sh=None, pa=7
        )
        other_opponent = TeamFactory(name="third", description="Third")
        Gameresult.objects.create(
            gameinfo=unscored_game, team=other_opponent, fh=1, sh=1, pa=None
        )

        # The scored game that should win, plus an older duplicate opponent.
        scored_gameday = GamedayFactory(
            season=season, league=league, date=TODAY - timedelta(days=10)
        )
        scored_game = GameinfoFactory(gameday=scored_gameday)
        Gameresult.objects.create(gameinfo=scored_game, team=team, fh=10, sh=0, pa=3)
        Gameresult.objects.create(
            gameinfo=scored_game, team=opponent, fh=3, sh=0, pa=10
        )
        older_gameday = GamedayFactory(
            season=season, league=league, date=TODAY - timedelta(days=40)
        )
        older_game = GameinfoFactory(gameday=older_gameday)
        Gameresult.objects.create(gameinfo=older_game, team=team, fh=1, sh=0, pa=1)
        Gameresult.objects.create(gameinfo=older_game, team=opponent, fh=1, sh=0, pa=1)

        with django_assert_num_queries(2):
            scores = providers._previous_scores(team, TODAY)

        assert scores == {opponent.pk: "Hinspiel 10:3"}

    def test_empty_history_returns_empty(self):
        team = TeamFactory(name="obscure", description="Obscure")

        assert providers._previous_scores(team, TODAY) == {}


@pytest.mark.django_db
class TestRosterCardWithoutMemberships:
    def test_minimum_is_none_without_memberships(self):
        team = TeamFactory(name="solo", description="Solo")

        card = providers._roster_card(team, [])

        assert card["key"] == "roster_checks"


@pytest.mark.django_db
class TestOfficialSignupBranch:
    def test_signup_card_is_rendered(self, django_assert_num_queries):
        official = OfficialFactory(team=TeamFactory(name="ref-team"))
        season = SeasonFactory(name="2025/2026")
        league = LeagueFactory(name="L")
        gameday = GamedayFactory(
            season=season, league=league, date=TODAY + timedelta(days=5)
        )
        GameinfoFactory(gameday=gameday)
        OfficialGamedaySignup.objects.create(official=official, gameday=gameday)

        with django_assert_num_queries(5):
            context = providers._official_context(official.pk, TODAY)

        keys = [card["key"] for card in context["cards"]]
        assert "official_signup" in keys


@pytest.mark.django_db
class TestExpiringLicencesBranches:
    def test_counts_only_licences_that_expire_before_the_gameday(
        self, django_assert_num_queries
    ):
        season = SeasonFactory(name="2025/2026")
        league = LeagueFactory(name="L")
        association, _ = Association.objects.get_or_create(
            abbr="TEST", defaults={"name": "Test"}
        )
        gameday = GamedayFactory(
            season=season, league=league, date=TODAY + timedelta(days=30)
        )
        game = GameinfoFactory(gameday=gameday)
        expiring_official = OfficialFactory(
            team=TeamFactory(name="expiring-team"), association=association
        )
        valid_official = OfficialFactory(
            team=TeamFactory(name="valid-team"), association=association
        )
        GameOfficial.objects.create(
            gameinfo=game, official=expiring_official, name="A", position="Referee"
        )
        GameOfficial.objects.create(
            gameinfo=game, official=valid_official, name="B", position="Side Judge"
        )
        licence = OfficialLicenseFactory(id=1, name="F1")
        OfficialLicenseHistory.objects.create(
            official=expiring_official,
            license=licence,
            created_at=TODAY - timedelta(days=350),
            result=1,
        )
        OfficialLicenseHistory.objects.create(
            official=valid_official,
            license=licence,
            created_at=TODAY - timedelta(days=10),
            result=1,
        )

        with django_assert_num_queries(2):
            assert providers._expiring_licences(gameday, TODAY) == 1


@pytest.mark.django_db
class TestAnonymousBuildContext:
    def test_unauthenticated_user_is_a_guest(self):
        class _Anonymous:
            is_authenticated = False
            is_staff = False
            username = "anon"
            first_name = ""
            last_name = ""

        context = build_context(_Anonymous(), today=TODAY)

        assert context["role"] == "guest"
