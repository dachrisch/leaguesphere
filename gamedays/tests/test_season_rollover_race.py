"""R2-1: the season rollover writes survive a double click.

Both write paths used to check for an existing ``(season, league)`` row and
then ``create``. Under the unique constraint a second request that passed the
check before the first one committed would hit ``IntegrityError`` (a 500).

- The assign view runs in autocommit and uses ``get_or_create``, which reads
  the row back after the conflict; the race is replayed by letting the first
  lookup miss a row that exists.
- The copy runs in one transaction, whose reads use its snapshot (REPEATABLE
  READ on MySQL/MariaDB), so a read-back cannot see a row another request
  committed meanwhile. It inserts in a savepoint and skips on the conflict
  instead. ``CopyRaceOnTwoConnectionsTest`` commits the row from a second
  connection after the copy took its snapshot (MySQL/MariaDB only: SQLite
  serialises writers, so the second connection would wait for the lock).
"""

from unittest import mock, skipUnless

from django.db.models import QuerySet
from django.db import DEFAULT_DB_ALIAS, connection, connections
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from gamedays.constants import LEAGUE_SEASON_LEAGUE_ASSIGN
from gamedays.models import SeasonLeagueTeam
from gamedays.service.season_rollover_service import copy_league_teams
from gamedays.tests.setup_factories.factories import (
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
    UserFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches

_real_get = QuerySet.get


def _first_lookup_misses():
    """Patch ``QuerySet.get`` so its first ``SeasonLeagueTeam`` lookup misses, as
    when the other request had not committed yet; later calls read the row."""
    calls = []

    def get(queryset, *args, **kwargs):
        if queryset.model is SeasonLeagueTeam:
            calls.append(kwargs)
        if len(calls) == 1 and queryset.model is SeasonLeagueTeam:
            raise queryset.model.DoesNotExist
        return _real_get(queryset, *args, **kwargs)

    return mock.patch.object(QuerySet, "get", autospec=True, side_effect=get)


class RolloverRaceTest(TestCase):
    def setUp(self):
        self.season = SeasonFactory(name="2026/2027")
        self.league = LeagueFactory(name="Premier Division")
        self.dragons = TeamFactory(name="dragons", description="Zenith Dragons")
        self.wolves = TeamFactory(name="wolves", description="Quantum Wolves")

    def test_assign_reads_back_the_row_a_concurrent_request_created(self):
        existing = SeasonLeagueTeamFactory(
            season=self.season, league=self.league, teams=[self.dragons]
        )
        self.client.force_login(UserFactory(username="rollover_staff"))
        url = reverse(
            LEAGUE_SEASON_LEAGUE_ASSIGN, args=[self.season.pk, self.league.pk]
        )

        pin_request_path_caches()
        # includes the rollout read of the season pages (R2-5), the leagues,
        # the row's current teams and, as dragons leave the current season,
        # the league's current season (R3-3)
        with _first_lookup_misses(), self.assertNumQueries(17):
            response = self.client.post(url, {"teams": [self.wolves.pk]})

        assert response.status_code == 302
        rows = SeasonLeagueTeam.objects.filter(season=self.season, league=self.league)
        assert [row.pk for row in rows] == [existing.pk]
        assert set(existing.teams.all()) == {self.wolves}

    def test_copy_skips_a_league_the_target_season_has(self):
        previous = SeasonFactory(name="2025/2026")
        SeasonLeagueTeamFactory(
            season=previous, league=self.league, teams=[self.wolves]
        )
        existing = SeasonLeagueTeamFactory(
            season=self.season, league=self.league, teams=[self.dragons]
        )

        # outer savepoint, sources, teams, savepoint, refused insert, rollback
        # to and release of the savepoint, release of the outer savepoint
        with self.assertNumQueries(8):
            summary = copy_league_teams(previous, self.season)

        assert (summary.created, summary.skipped) == (0, 1)
        rows = SeasonLeagueTeam.objects.filter(season=self.season, league=self.league)
        assert [row.pk for row in rows] == [existing.pk]
        assert set(existing.teams.all()) == {self.dragons}


@skipUnless(connection.vendor == "mysql", "needs a second connection writing")
class CopyRaceOnTwoConnectionsTest(TransactionTestCase):
    def setUp(self):
        self.previous = SeasonFactory(name="2025/2026")
        self.season = SeasonFactory(name="2026/2027")
        self.league = LeagueFactory(name="Premier Division")
        self.wolves = TeamFactory(name="wolves", description="Quantum Wolves")
        SeasonLeagueTeamFactory(
            season=self.previous, league=self.league, teams=[self.wolves]
        )

    def _commit_from_another_connection(self):
        """The double click's other request: a second connection (autocommit)
        inserts the same league and commits."""
        other = connections.create_connection(DEFAULT_DB_ALIAS)
        table = other.ops.quote_name(SeasonLeagueTeam._meta.db_table)
        try:
            with other.cursor() as cursor:
                cursor.execute(
                    f"INSERT INTO {table} (season_id, league_id) VALUES (%s, %s)",
                    [self.season.pk, self.league.pk],
                )
                return cursor.lastrowid
        finally:
            other.close()

    def test_copy_skips_a_row_committed_after_its_snapshot(self):
        real_create = SeasonLeagueTeam.objects.create
        committed = []

        def create(**kwargs):
            # the copy has read its sources (snapshot taken); now the other
            # request commits the same league before this insert
            if not committed:
                committed.append(self._commit_from_another_connection())
            return real_create(**kwargs)

        with mock.patch.object(SeasonLeagueTeam.objects, "create", create):
            # begin, sources, teams, savepoint, refused insert, rollback to and
            # release of the savepoint, commit
            with self.assertNumQueries(8):
                summary = copy_league_teams(self.previous, self.season)

        assert (summary.created, summary.skipped) == (0, 1)
        rows = SeasonLeagueTeam.objects.filter(season=self.season, league=self.league)
        assert [row.pk for row in rows] == committed
