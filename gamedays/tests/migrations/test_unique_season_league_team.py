"""R2-1: merge duplicate ``SeasonLeagueTeam(season, league)`` rows, then constrain.

The duplicates the migration merges cannot exist once the constraint is in the
schema, and CI builds the test database without migrations. So the merge tests
drop the constraint, seed historic duplicates, run the migration's merge
function and put the constraint back, which only succeeds when the merge left
no duplicate behind. DDL commits implicitly on MySQL, hence
``TransactionTestCase``.
"""

import importlib
from io import StringIO
from unittest import mock

from django.apps import apps
from django.core.management import call_command
from django.db import IntegrityError, connection, migrations, transaction
from django.test import SimpleTestCase, TestCase, TransactionTestCase

from gamedays.models import SeasonLeagueTeam
from gamedays.tests.setup_factories.factories import (
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)

_migration = importlib.import_module(
    "gamedays.migrations.0050_unique_season_league_team"
)
_CONSTRAINT = SeasonLeagueTeam._meta.constraints[0]


def _report():
    out = StringIO()
    call_command("report_duplicate_season_league_teams", stdout=out)
    return out.getvalue()


def _team_ids(slt):
    return set(slt.teams.values_list("pk", flat=True))


class MergeDuplicateSeasonLeagueTeamsTest(TransactionTestCase):
    def setUp(self):
        # SQLite drops a constraint by rebuilding the table from the model's
        # Meta, so the constraint is hidden from the Meta while it is dropped.
        with (
            connection.schema_editor() as editor,
            mock.patch.object(SeasonLeagueTeam._meta, "constraints", []),
        ):
            editor.remove_constraint(SeasonLeagueTeam, _CONSTRAINT)
        self.constraint_dropped = True

    def tearDown(self):
        if self.constraint_dropped:
            SeasonLeagueTeam.objects.all().delete()
            self._add_constraint()

    def _add_constraint(self):
        with connection.schema_editor() as editor:
            editor.add_constraint(SeasonLeagueTeam, _CONSTRAINT)
        self.constraint_dropped = False

    @staticmethod
    def _merge():
        # Called inside ``transaction.atomic()``: that turns the merge's own
        # transaction into a savepoint, so the count is the same on SQLite
        # (which logs BEGIN) and MySQL.
        _migration.merge_duplicate_season_league_teams(apps, schema_editor=None)

    def test_merge_keeps_the_union_of_teams_in_the_lowest_pk(self):
        season = SeasonFactory(name="2025")
        league = LeagueFactory(name="Premier Division")
        shared, only_first, only_second = (
            TeamFactory(name=name) for name in ("shared", "first", "second")
        )
        first = SeasonLeagueTeamFactory(
            season=season, league=league, teams=[shared, only_first]
        )
        # Historic duplicates: two rows with different teams and an empty one.
        second = SeasonLeagueTeamFactory(
            season=season, league=league, teams=[shared, only_second]
        )
        empty = SeasonLeagueTeam.objects.create(season=season, league=league)
        assert "2025 / Premier Division: 3 Zuordnungen" in _report()

        # rows, links, savepoint, insert, collect, delete links, delete rows,
        # release
        with transaction.atomic(), self.assertNumQueries(8):
            self._merge()

        rows = list(SeasonLeagueTeam.objects.filter(season=season, league=league))
        assert [row.pk for row in rows] == [first.pk]
        assert _team_ids(first) == {shared.pk, only_first.pk, only_second.pk}
        assert not SeasonLeagueTeam.objects.filter(pk__in=[second.pk, empty.pk])
        assert "Keine Duplikate" in _report()
        self._add_constraint()

    def test_merge_of_the_production_case(self):
        # Pre-check B1 (#2868 C-24): one duplicate group, rows 324 and 398 with
        # the same 26 teams; 398 also holds one more team.
        season = SeasonFactory(name="2026")
        league = LeagueFactory(name="First League")
        shared = [TeamFactory(name=f"team-{n:02}") for n in range(1, 27)]
        extra = TeamFactory(name="team-extra")
        first = SeasonLeagueTeam.objects.create(pk=324, season=season, league=league)
        first.teams.set(shared)
        second = SeasonLeagueTeam.objects.create(pk=398, season=season, league=league)
        second.teams.set([*shared, extra])

        # rows, links, savepoint, insert of the one moved link, collect, delete
        # links, delete rows, release
        with transaction.atomic(), self.assertNumQueries(8):
            self._merge()

        rows = list(SeasonLeagueTeam.objects.filter(season=season, league=league))
        assert [row.pk for row in rows] == [324]
        assert _team_ids(first) == {team.pk for team in [*shared, extra]}
        assert len(_team_ids(first)) == 27
        assert not SeasonLeagueTeam.teams.through.objects.filter(
            seasonleagueteam_id=398
        ).exists()
        self._add_constraint()

    def test_merge_leaves_other_seasons_and_leagues_alone(self):
        season, other_season = SeasonFactory(name="2025"), SeasonFactory(name="2026")
        league, other_league = LeagueFactory(name="Nord"), LeagueFactory(name="Süd")
        team_a, team_b, team_c = (TeamFactory(name=name) for name in "abc")
        kept = SeasonLeagueTeamFactory(season=season, league=league, teams=[team_a])
        SeasonLeagueTeamFactory(season=season, league=league, teams=[team_b])
        same_league_next_season = SeasonLeagueTeamFactory(
            season=other_season, league=league, teams=[team_c]
        )
        same_season_other_league = SeasonLeagueTeamFactory(
            season=season, league=other_league, teams=[team_c]
        )
        # A second duplicate group: the query count does not grow with it.
        other_kept = SeasonLeagueTeamFactory(
            season=other_season, league=other_league, teams=[team_a]
        )
        SeasonLeagueTeamFactory(
            season=other_season, league=other_league, teams=[team_a]
        )

        with transaction.atomic(), self.assertNumQueries(8):
            self._merge()

        assert SeasonLeagueTeam.objects.count() == 4
        assert _team_ids(kept) == {team_a.pk, team_b.pk}
        assert _team_ids(same_league_next_season) == {team_c.pk}
        assert _team_ids(same_season_other_league) == {team_c.pk}
        assert _team_ids(other_kept) == {team_a.pk}
        assert "Keine Duplikate" in _report()
        self._add_constraint()

    def test_merge_without_duplicates_changes_nothing(self):
        team = TeamFactory()
        row = SeasonLeagueTeamFactory(teams=[team])

        with transaction.atomic(), self.assertNumQueries(1):
            self._merge()

        assert list(SeasonLeagueTeam.objects.all()) == [row]
        assert _team_ids(row) == {team.pk}

    def test_merge_runs_again_without_effect(self):
        season, league = SeasonFactory(), LeagueFactory()
        team = TeamFactory()
        kept = SeasonLeagueTeamFactory(season=season, league=league, teams=[team])
        SeasonLeagueTeamFactory(season=season, league=league, teams=[team])
        # Nothing moves (same team), so no insert.
        with transaction.atomic(), self.assertNumQueries(7):
            self._merge()

        with transaction.atomic(), self.assertNumQueries(1):
            self._merge()

        assert list(SeasonLeagueTeam.objects.all()) == [kept]
        assert _team_ids(kept) == {team.pk}


class UniqueSeasonLeagueTeamConstraintTest(TestCase):
    def test_a_second_row_for_the_same_season_and_league_is_refused(self):
        existing = SeasonLeagueTeamFactory()

        with self.assertNumQueries(1), self.assertRaises(IntegrityError):
            SeasonLeagueTeam.objects.create(
                season=existing.season, league=existing.league
            )

    def test_the_same_league_in_another_season_is_allowed(self):
        existing = SeasonLeagueTeamFactory(season=SeasonFactory(name="2025"))
        other_season = SeasonFactory(name="2026")

        with self.assertNumQueries(1):
            SeasonLeagueTeam.objects.create(season=other_season, league=existing.league)

        assert SeasonLeagueTeam.objects.filter(league=existing.league).count() == 2


class MigrationReverseTest(SimpleTestCase):
    def test_reverse_drops_the_constraint_and_does_not_split_merged_rows(self):
        merge, constraint = _migration.Migration.operations

        assert isinstance(merge, migrations.RunPython)
        assert merge.reverse_code is migrations.RunPython.noop
        assert isinstance(constraint, migrations.AddConstraint)
        assert constraint.reversible
        assert constraint.constraint == _CONSTRAINT
