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
                ]
            )
            Team.objects.filter(name="Migration One").update(club=None)
            Team.objects.filter(name="Migration Two Team").update(club=None)

            MIGRATION.assign_standalone_clubs(django_apps, None)

            one = Team.objects.get(name="Migration One")
            two = Team.objects.get(name="Migration Two Team")
            sg = Team.objects.get(name="Migration SG")
            assert one.club_id is not None
            assert one.club.name == "Migration One"
            assert one.club.slug == "migration-one"
            assert one.club.association_id == association.pk
            assert two.club.name == f"Migration Two ({two.pk})"
            assert two.club.slug == f"migration-two-{two.pk}"
            assert sg.club_id is None
        finally:
            MIGRATION.assign_standalone_clubs(django_apps, None)
            with connection.schema_editor() as editor:
                editor.add_constraint(Team, constraint)
