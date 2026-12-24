"""Seed the curated table list from the live schema.

Runs automatically after every deploy's migrate through the post_migrate hook
in DbaccessConfig.ready(). It can still be run by hand:

    python manage.py dbaccess_sync_tables

Rows for tables that no longer exist are pruned: the sidecar grants SELECT from
every grantable row, and a dropped table (the old passcheck_* ones after the
roster rewrite) aborted the whole mint with ERROR 1146.

Tables on NEVER_GRANTABLE are inserted with grantable=False rather than
skipped, so the request form can explain why they are missing instead of the
person inventing a name that the sidecar will reject three minutes later.
"""

from django.core.management.base import BaseCommand

from dbaccess.sync import NEVER_GRANTABLE, prune_stale_tables, sync_tables

__all__ = ["Command", "NEVER_GRANTABLE", "prune_stale_tables"]


class Command(BaseCommand):
    help = "Sync GrantableTable with the tables that exist in the database."

    def handle(self, *args, **options):
        result = sync_tables()
        self.stdout.write(
            self.style.SUCCESS(
                f"dbaccess_sync_tables: {result['tables']} tables "
                f"({result['created']} new, {result['updated']} existing), "
                f"{len(result['removed'])} stale removed, "
                f"{len(NEVER_GRANTABLE)} permanently withheld"
            )
        )
