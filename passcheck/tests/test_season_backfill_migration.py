"""Migration 0012: backfill ``Playerlist.season`` from the ``joined_on`` year.

Plan Phase 2 (rev2 §4.3): a row joins the season whose slug or name contains
its ``joined_on`` year; a tie goes to the greatest slug; no match leaves the
row on the legacy year fallback (``NULL``). The reverse clears the column.
"""

import importlib
from datetime import date

from django.apps import apps as django_apps
from django.test import TestCase

from gamedays.models import Season
from gamedays.tests.setup_factories.factories import TeamFactory
from passcheck.models import Playerlist
from passcheck.tests.setup_factories.factories_passcheck import PlayerlistFactory

MIGRATION = "passcheck.migrations.0012_backfill_playerlist_season"


def _migration():
    return importlib.import_module(MIGRATION)


class TestSeasonBackfill(TestCase):
    def setUp(self):
        self.team = TeamFactory(name="Backfill Team")

    def _row(self, joined_on):
        return PlayerlistFactory(team=self.team, joined_on=joined_on)

    def test_matches_the_season_whose_name_contains_the_joined_year(self):
        season = Season.objects.create(name="Saison 2026")
        row = self._row(date(2026, 3, 1))
        with self.assertNumQueries(3):
            _migration().backfill_seasons(django_apps, None)
        row.refresh_from_db()
        assert row.season_id == season.pk

    def test_matches_the_season_whose_slug_contains_the_joined_year(self):
        season = Season.objects.create(name="Winterrunde", slug="winterrunde-2025")
        row = self._row(date(2025, 9, 30))
        with self.assertNumQueries(3):
            _migration().backfill_seasons(django_apps, None)
        row.refresh_from_db()
        assert row.season_id == season.pk

    def test_a_row_without_a_matching_season_stays_on_the_legacy_fallback(self):
        Season.objects.create(name="Saison 2026")
        row = self._row(date(2019, 4, 1))
        with self.assertNumQueries(2):
            _migration().backfill_seasons(django_apps, None)
        row.refresh_from_db()
        assert row.season_id is None

    def test_a_tie_goes_to_the_greatest_slug(self):
        Season.objects.create(name="Runde 2026", slug="a-runde-2026")
        winner = Season.objects.create(name="Runde 2026 b", slug="b-runde-2026")
        row = self._row(date(2026, 3, 1))
        with self.assertNumQueries(3):
            _migration().backfill_seasons(django_apps, None)
        row.refresh_from_db()
        assert row.season_id == winner.pk

    def test_the_year_must_not_be_a_fragment_of_a_longer_number(self):
        Season.objects.create(name="Saison 12026")
        row = self._row(date(2026, 3, 1))
        with self.assertNumQueries(2):
            _migration().backfill_seasons(django_apps, None)
        row.refresh_from_db()
        assert row.season_id is None

    def test_the_query_count_does_not_grow_with_the_number_of_rows(self):
        season = Season.objects.create(name="Saison 2026")
        for day in range(1, 11):
            self._row(date(2026, 3, day))
        with self.assertNumQueries(3):
            _migration().backfill_seasons(django_apps, None)
        assert Playerlist.objects.filter(season=season).count() == 10

    def test_the_reverse_clears_every_season(self):
        season = Season.objects.create(name="Saison 2026")
        row = self._row(date(2026, 3, 1))
        _migration().backfill_seasons(django_apps, None)
        row.refresh_from_db()
        assert row.season_id == season.pk
        with self.assertNumQueries(1):
            _migration().clear_seasons(django_apps, None)
        row.refresh_from_db()
        assert row.season_id is None

    def test_the_field_is_nullable_so_legacy_rows_keep_working(self):
        row = self._row(date(2019, 4, 1))
        assert row.season_id is None
        with self.assertNumQueries(1):
            assert Playerlist.objects.filter(pk=row.pk).exists() is True
