"""Report missing rollout rows (R1-8). Exit code 1 when there are gaps."""

from django.core.management.base import BaseCommand, CommandError

from access.service.rollout import missing_rows


class Command(BaseCommand):
    help = "Report leagues and areas without a rollout row (a missing row means off)."

    def handle(self, *args, **options):
        gaps = missing_rows()
        for league_id, area in gaps:
            self.stdout.write(
                f"missing: {'platform' if league_id is None else league_id} {area}"
            )
        if gaps:
            raise CommandError(f"{len(gaps)} rollout row(s) missing")
        self.stdout.write("rollout rows complete")
