"""Report queued notification email deliveries for operators and monitoring."""

from django.core.management.base import BaseCommand, CommandError

from notifications import worker


class Command(BaseCommand):
    help = (
        "Report notification email delivery counts and fail when permanent "
        "failures exist (use --allow-failures for a report-only run)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--allow-failures",
            action="store_true",
            help="Exit 0 even when failed deliveries exist.",
        )

    def handle(self, *args, **options):
        report = worker.delivery_report()
        age = report["oldest_pending_age_seconds"]
        oldest = f"{age}s" if age is not None else "-"
        self.stdout.write(
            f"notification deliveries: enabled={str(report['enabled']).lower()} "
            f"pending={report['pending']} due={report['due']} "
            f"stuck={report['stuck']} failed={report['failed']} "
            f"sent={report['sent']} skipped={report['skipped']} "
            f"recorded={report['recorded']} oldest_pending_age={oldest}"
        )
        if report["failed"] and not options["allow_failures"]:
            raise CommandError(
                f"{report['failed']} EmailDelivery row(s) failed; "
                "inspect /admin/notifications/emaildelivery/ filtered by Failed."
            )
