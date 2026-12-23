import datetime

from django.test import TestCase

from core.authz import Actor
from gamedays.models import Gameday
from gamedays.service import league_season
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    LeagueFactory,
    SeasonFactory,
)

LEAGUE = "AFVBy (Bayernpokal)"


def _gameday(day, name="Spieltag", league=LEAGUE, season=None, **kwargs):
    return GamedayFactory(
        name=name,
        date=day,
        league=LeagueFactory(name=league),
        season=season or SeasonFactory(name=str(day.year)),
        **kwargs,
    )


class LeagueSeasonTest(TestCase):
    def test_season_gamedays_are_the_leagues_year_ordered_by_date_and_name(self):
        second = _gameday(datetime.date(2025, 5, 1), name="B")
        first = _gameday(datetime.date(2025, 5, 1), name="A")
        _gameday(datetime.date(2024, 5, 1))
        _gameday(datetime.date(2025, 5, 1), league="other")

        with self.assertNumQueries(1):
            result = list(league_season.season_gamedays(LEAGUE, 2025, Actor()))

        assert result == [first, second]

    def test_gamedays_of_the_same_date_and_name_are_ordered_by_pk(self):
        # MariaDB returns ties in any order, so the order must name the key.
        with self.assertNumQueries(0):
            queryset = league_season.season_gamedays(LEAGUE, 2025, Actor())
        assert queryset.query.order_by == ("date", "name", "pk")

        first = _gameday(datetime.date(2025, 5, 1), name="Spieltag")
        second = _gameday(datetime.date(2025, 5, 1), name="Spieltag")

        with self.assertNumQueries(1):
            result = list(queryset)

        assert result == [first, second]
        assert [gameday.pk for gameday in result] == sorted([first.pk, second.pk])

    def test_final_and_relegation_gamedays_are_not_counted(self):
        regular = _gameday(datetime.date(2025, 5, 1))
        _gameday(datetime.date(2025, 6, 1), name="FINAL8")
        _gameday(datetime.date(2025, 7, 1), name="Halbfinale")
        _gameday(datetime.date(2025, 8, 1), name="relegation Süd")

        with self.assertNumQueries(1):
            result = list(
                league_season.counted(
                    league_season.season_gamedays(LEAGUE, 2025, Actor())
                )
            )

        assert result == [regular]

    def test_draft_gameday_is_hidden_from_anonymous(self):
        published = _gameday(datetime.date(2025, 5, 1))
        _gameday(datetime.date(2024, 5, 1), status=Gameday.STATUS_DRAFT)
        _gameday(
            datetime.date(2025, 6, 1),
            status=Gameday.STATUS_DRAFT,
            season=SeasonFactory(name="draft season"),
        )

        with self.assertNumQueries(3):
            assert list(league_season.season_gamedays(LEAGUE, 2025, Actor())) == [
                published
            ]
            assert league_season.season_years(LEAGUE, Actor()) == [2025]
            assert (
                league_season.season_record(LEAGUE, 2025, Actor()) == published.season
            )

    def test_a_year_no_calendar_has_has_no_gamedays(self):
        _gameday(datetime.date(2025, 5, 1))

        with self.assertNumQueries(0):
            for year in (0, 10000):
                assert list(league_season.season_gamedays(LEAGUE, year, Actor())) == []

    def test_years_newest_first(self):
        for year in (2023, 2025, 2024):
            _gameday(datetime.date(year, 5, 1))
            _gameday(datetime.date(year, 6, 1))

        with self.assertNumQueries(1):
            assert league_season.season_years(LEAGUE, Actor()) == [2025, 2024, 2023]

    def test_season_record_is_the_latest_gamedays_season(self):
        _gameday(datetime.date(2025, 5, 1), season=SeasonFactory(name="old"))
        latest = _gameday(datetime.date(2025, 9, 1), season=SeasonFactory(name="new"))

        with self.assertNumQueries(1):
            assert league_season.season_record(LEAGUE, 2025, Actor()) == latest.season

    def test_without_gamedays_every_league_of_the_name_is_looked_up(self):
        season = SeasonFactory(name="2025")
        league = LeagueFactory(name=LEAGUE)

        with self.assertNumQueries(3):
            result = league_season.season_and_league_ids(LEAGUE, 2025, Actor())

        assert result == (season, [league.pk])

    def test_season_record_falls_back_to_the_season_named_like_the_year(self):
        season = SeasonFactory(name="2025")

        with self.assertNumQueries(5):
            assert league_season.season_record(LEAGUE, 2025, Actor()) == season
            assert league_season.season_record(LEAGUE, 1999, Actor()) is None
