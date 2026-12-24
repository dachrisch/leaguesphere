"""Seed the curated table list from the live schema.

Run once after deploy, and again whenever the schema changes:

    python manage.py dbaccess_sync_tables

Rows for tables that no longer exist are pruned: the sidecar grants SELECT from
every grantable row, and a dropped table (the old ``passcheck_*`` ones after the
roster rewrite) aborted the whole mint with ERROR 1146.

The sidecar's own ``bak_<table>_<date>`` copies are left out, and rows an earlier
sync added for them are pruned: every session gets SELECT on every grantable
row, so listing them opened all old copies to each new account. The copies stay
in the database, and a session can still read the ones taken for its request -
the sidecar grants those by name.

Tables on ``NEVER_GRANTABLE`` are inserted with ``grantable=False`` rather than
skipped, so the request form can explain why they are missing instead of the
person inventing a name that the sidecar will reject three minutes later.
"""

import re

from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from dbaccess.models import GrantableTable

# Identity, sessions, tokens and the access trail: nobody needs these to repair
# data, and every one of them is a credential or a trail in itself. Until
# 2026-10-27 this list only bounded what could be *requested* - the sidecar
# granted SELECT on the whole schema, so all of these were readable anyway
# (including `dbaccess_request.secret`, the plaintext password of every live
# session). tick.sh now grants per table; this list is what it grants from.
NEVER_GRANTABLE = {
    "auth_user": "user accounts and password hashes",
    "auth_user_groups": "user accounts",
    "auth_user_user_permissions": "user accounts",
    "auth_permission": "permission definitions",
    "auth_group": "role definitions",
    "auth_group_permissions": "role definitions",
    "django_session": "session keys",
    "django_admin_log": "the admin audit trail",
    "django_migrations": "schema state",
    "django_content_type": "framework metadata",
    # Bearer credentials: a SELECT here is a login as somebody else.
    "knox_authtoken": "API token digests",
    "oauth2_provider_accesstoken": "OAuth2 bearer tokens",
    "oauth2_provider_refreshtoken": "OAuth2 refresh tokens",
    "oauth2_provider_idtoken": "OAuth2 ID tokens",
    "oauth2_provider_grant": "OAuth2 grants",
    "oauth2_provider_application": "OAuth2 client secrets",
    "officials_moodleremembertoken": "Moodle access token",
    # The feature's own tables: `secret` is the plaintext credential until the
    # first reveal, and the trail is not the reader's business.
    "dbaccess_request": "temporary access requests and their credentials",
    "dbaccess_event": "the temporary access trail",
    "dbaccess_grantabletable": "the allow-list itself",
}

# `snapshot_for` in deployed/dba/tick.sh: `bak_<table>_<date>`, or
# `bak_<shortened>_<hash>_<date>` when that would not fit an identifier.
SNAPSHOT_NAME = re.compile(r"bak_.+_[0-9]{8}")


def is_snapshot(name):
    """Whether ``name`` is a copy the sidecar took before a session."""
    return SNAPSHOT_NAME.fullmatch(name) is not None


def prune_stale_tables(existing_names):
    """Delete allow-list rows for tables that are not in ``existing_names``.

    A table dropped by a migration keeps its row otherwise - still
    ``grantable=True`` - and the sidecar grants SELECT from every grantable
    row, so one missing table aborts the whole mint with ERROR 1146 (that is
    how the dropped ``passcheck_*`` tables broke prod requests after the
    roster rewrite). Returns the removed names, sorted.
    """
    stale = list(
        GrantableTable.objects.exclude(name__in=existing_names).order_by("name")
    )
    if not stale:
        return []
    removed = [row.name for row in stale]
    GrantableTable.objects.filter(pk__in=[row.pk for row in stale]).delete()
    return removed


class Command(BaseCommand):
    help = "Sync GrantableTable with the tables that exist in the database."

    def handle(self, *args, **options):
        # Django's introspection instead of information_schema: the same call
        # works on MariaDB in prod and on SQLite in the test suite, so the
        # command is testable without a MySQL service.
        found = connection.introspection.table_names()
        names = sorted(name for name in found if not is_snapshot(name))
        if not names:
            # Pruning against an empty schema would empty the allow-list and
            # every mint would then fail with "the allow-list is empty". An
            # empty answer is a broken connection, not a real schema.
            raise CommandError(
                "dbaccess_sync_tables: the database reports no tables - "
                "refusing to prune the allow-list. Check the database connection."
            )

        created = updated = 0
        for name in names:
            note = NEVER_GRANTABLE.get(name, "")
            obj, was_created = GrantableTable.objects.update_or_create(
                name=name,
                defaults={"grantable": not note, "note": note},
            )
            created += int(was_created)
            updated += int(not was_created)

        removed = prune_stale_tables(names)

        self.stdout.write(
            self.style.SUCCESS(
                f"dbaccess_sync_tables: {len(names)} tables "
                f"({created} new, {updated} existing), "
                f"{len(removed)} stale removed, "
                f"{len(found) - len(names)} snapshots skipped, "
                f"{len(NEVER_GRANTABLE)} permanently withheld"
            )
        )
