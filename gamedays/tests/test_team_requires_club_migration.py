"""Backfill migration for teams without a club (#3240)."""

import importlib

from django.apps import apps as django_apps
from django.db import connection
from django.test import TransactionTestCase

from gamedays.models import Club, Team
from gamedays.tests.setup_factories.factories import AssociationFactory

MIGRATION = importlib.import_module("gamedays.migrations.0066_team_requires_club")


class TestTeamRequiresClubMigration(TransactionTestCase):
    def _constraint(self):
        return next(
            constraint
            for constraint in Team._meta.constraints
            if constraint.name == "gamedays_team_nonsg_has_club"
        )

    # query-assertion-exempt: replays a data migration, not a runtime budget
    def test_assigns_standalone_clubs_to_clubless_teams(self):
        constraint = self._constraint()
        with connection.schema_editor() as editor:
            editor.remove_constraint(Team, constraint)
        try:
            association = AssociationFactory(abbr="BHV", name="Bayerischer Verband")
            Club.objects.create(name="Migration Two")
            old_dummy_club = Club.objects.create(name="Old Dummy Club")
            Team.objects.bulk_create(
                [
                    Team(
                        name="Migration One",
                        description="Migration One",
                        location="x",
                        association=association,
                    ),
                    Team(
                        name="Migration Two Team",
                        description="Migration Two",
                        location="x",
                        association=association,
                    ),
                    Team(
                        name="Migration SG",
                        description="Migration SG",
                        location="x",
                        is_sg=True,
                    ),
                    Team(
                        name="Migration Dummy One",
                        description="Migration Dummy One",
                        location="dummy",
                    ),
                    Team(
                        name="Migration Dummy Two",
                        description="Migration Dummy Two",
                        location="dummy",
                        club=old_dummy_club,
                    ),
                ]
            )
            Team.objects.filter(name="Migration One").update(club=None)
            Team.objects.filter(name="Migration Two Team").update(club=None)
            Team.objects.filter(name__startswith="Migration Dummy").update(club=None)

            MIGRATION.assign_standalone_clubs(django_apps, None)

            one = Team.objects.get(name="Migration One")
            two = Team.objects.get(name="Migration Two Team")
            sg = Team.objects.get(name="Migration SG")
            dummy_one = Team.objects.get(name="Migration Dummy One")
            dummy_two = Team.objects.get(name="Migration Dummy Two")
            assert one.club_id is not None
            assert one.club.name == "Migration One"
            assert one.club.slug == "migration-one"
            assert one.club.association_id == association.pk
            assert two.club.name == f"Migration Two ({two.pk})"
            assert two.club.slug == f"migration-two-{two.pk}"
            assert sg.club_id is None
            assert dummy_one.club.name == "dummy"
            assert dummy_one.club.slug == "dummy"
            assert dummy_one.club_id == dummy_two.club_id
            assert not Club.objects.filter(name="Migration Dummy One").exists()
            assert not Club.objects.filter(name="Migration Dummy Two").exists()
        finally:
            MIGRATION.assign_standalone_clubs(django_apps, None)
            with connection.schema_editor() as editor:
                editor.add_constraint(Team, constraint)
