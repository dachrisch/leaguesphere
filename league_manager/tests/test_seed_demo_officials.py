"""The demo seed's officials (issue #3423, bug 14)."""

from django.test import TestCase

from league_manager.management.commands.seed_demo_data import Command
from officials.models import Official


class TestSeedDemoOfficials(TestCase):
    def test_without_games_no_officials_are_seeded(self):
        with self.assertNumQueries(0):
            self.assertEqual(Command().create_officials([], []), 0)
        self.assertFalse(Official.objects.exists())
