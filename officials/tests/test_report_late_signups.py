from datetime import date, timedelta
from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from gamedays.tests.setup_factories.db_setup import DBSetup
from officials.models import Official, OfficialGamedaySignup
from officials.tests.setup_factories.db_setup_officials import DbSetupOfficials


class TestReportLateSignups(TestCase):
    def test_counts_signups_created_after_gameday_date_without_deleting(self):
        DbSetupOfficials().create_officials_and_team()
        official = Official.objects.first()
        past = DBSetup().create_empty_gameday()
        past.date = date.today() - timedelta(days=3)
        past.save()
        future = DBSetup().create_empty_gameday()
        future.date = date.today() + timedelta(days=3)
        future.save()
        OfficialGamedaySignup.objects.create(gameday=past, official=official)
        OfficialGamedaySignup.objects.create(gameday=future, official=official)
        out = StringIO()
        with self.assertNumQueries(1):
            call_command("report_late_signups", stdout=out)
        assert "Late signups (created after gameday date): 1" in out.getvalue()
        assert OfficialGamedaySignup.objects.count() == 2
