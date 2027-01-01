from datetime import timedelta

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from gamedays.models import FlagFunEvent


class PurgeOldFlagFunEventsCommandTests(TestCase):
    def _create_event_aged_days(self, days):
        event = FlagFunEvent.objects.create(
            action=FlagFunEvent.ACTION_CREATED,
            outcome=FlagFunEvent.OUTCOME_SUCCESS,
        )
        FlagFunEvent.objects.filter(pk=event.pk).update(
            created_at=timezone.now() - timedelta(days=days)
        )
        return event

    def test_dry_run_deletes_nothing(self):
        self._create_event_aged_days(500)

        with self.assertNumQueries(1):
            call_command("purge_old_flagfun_events")

        assert FlagFunEvent.objects.count() == 1

    def test_execute_deletes_only_events_older_than_400_days_by_default(self):
        old_event = self._create_event_aged_days(401)
        recent_event = self._create_event_aged_days(399)

        with self.assertNumQueries(2):
            call_command("purge_old_flagfun_events", "--execute")

        remaining_ids = set(FlagFunEvent.objects.values_list("id", flat=True))
        assert old_event.id not in remaining_ids
        assert recent_event.id in remaining_ids

    def test_execute_respects_custom_days(self):
        event = self._create_event_aged_days(40)

        with self.assertNumQueries(2):
            call_command("purge_old_flagfun_events", "--days", "30", "--execute")

        assert not FlagFunEvent.objects.filter(id=event.id).exists()

    # query-assertion-exempt: validation rejects before deletion; the command query counts are asserted in the other tests
    def test_non_positive_days_is_rejected_before_anything_is_deleted(self):
        self._create_event_aged_days(1)

        for days in ("0", "-5"):
            with self.assertRaises(CommandError):
                call_command(
                    "purge_old_flagfun_events",
                    "--days",
                    days,
                    "--execute",
                )

        assert FlagFunEvent.objects.count() == 1
