"""Delete audit rows past their retention (R4-5; R47, D24).

Grant changes and team join link events (``RoleAudit``), the system admins'
writes (``AuditEvent``) and rollout changes (``RolloutAudit``) are kept 12
months, the sampled refusals (``DenialAudit``) 90 days. ``--dry-run`` only
counts. Run it daily (the deployment's cron).
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from access.models import AuditEvent, DenialAudit, RoleAudit, RolloutAudit

YEAR = timedelta(days=365)
DENIALS = timedelta(days=90)
BATCH = 5000
RETENTION = (
    (RoleAudit, YEAR),
    (AuditEvent, YEAR),
    (RolloutAudit, YEAR),
    (DenialAudit, DENIALS),
)


def purge(now=None, dry_run=False):
    """``{model label: rows}`` deleted (or, dry, that would be)."""
    now = now or timezone.now()
    counts = {}
    for model, keep in RETENTION:
        old = model.objects.filter(at__lt=now - keep)
        if dry_run:
            counts[model._meta.label] = old.count()
            continue
        deleted = 0
        while True:  # in batches, so no long table lock on a large first run
            pks = list(old.values_list("pk", flat=True)[:BATCH])
            if not pks:
                break
            batch = model.objects.filter(pk__in=pks)
            # a plain DELETE: these append-only rows have no signals or
            # dependents (Django's private _raw_delete skips the collector)
            deleted += batch._raw_delete(batch.db)
        counts[model._meta.label] = deleted
    return counts


class Command(BaseCommand):
    help = "Delete audit rows past their retention (12 months; denials 90 days)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, dry_run=False, **options):
        for label, count in purge(dry_run=dry_run).items():
            verb = "would delete" if dry_run else "deleted"
            self.stdout.write(f"{label}: {verb} {count}")
