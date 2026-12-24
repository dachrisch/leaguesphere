"""Keep the curated allow-list in step with the live database schema."""

from __future__ import annotations

import logging

from django.core.management.base import CommandError
from django.db import connection

from dbaccess.models import GrantableTable

logger = logging.getLogger(__name__)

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


def prune_stale_tables(existing_names):
    """Delete allow-list rows for tables that are no longer in the schema.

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


def sync_tables():
    """Sync GrantableTable with the tables that exist in the database.

    Returns the number of tables seen plus the created/updated/removed counts.
    Raises CommandError when introspection reports an empty schema: pruning
    against that would empty the allow-list and break every mint.
    """
    # Django's introspection instead of information_schema: the same call
    # works on MariaDB in prod and on SQLite in the test suite, so the sync is
    # testable without a MySQL service.
    names = sorted(connection.introspection.table_names())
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
        _, was_created = GrantableTable.objects.update_or_create(
            name=name,
            defaults={"grantable": not note, "note": note},
        )
        created += int(was_created)
        updated += int(not was_created)

    removed = prune_stale_tables(names)
    return {
        "tables": len(names),
        "created": created,
        "updated": updated,
        "removed": removed,
    }


def sync_tables_on_migrate(sender, using=None, verbosity=0, **kwargs):
    """Heal the allow-list as part of manage.py migrate.

    Connected from DbaccessConfig.ready() to Django's post_migrate signal, so
    a normal deploy adds new tables, marks never-grantable ones and prunes
    rows for tables that have been dropped - without a manual command.
    """
    try:
        result = sync_tables()
    except CommandError as exc:
        # An empty introspection answer is a broken connection; leave the
        # existing allow-list alone rather than pruning it to nothing.
        logger.warning("Skipping dbaccess allow-list sync: %s", exc)
        return
    logger.info(
        "dbaccess allow-list synced after migrate: %(tables)s tables, "
        "%(created)s new, %(updated)s existing, %(removed_count)s removed",
        {
            "tables": result["tables"],
            "created": result["created"],
            "updated": result["updated"],
            "removed_count": len(result["removed"]),
        },
    )
