"""Copy the roster domain from passcheck into roster, without touching passcheck.

Expand phase of the cutover (plan: ``docs/topics/planning/current/2026-12-01-
roster-management-plan.md``, rev3). Roster owns the tables from ``0001_initial``
on; until the alpha gate passcheck's tables stay the system of record, so this
migration seeds roster from them and stops there.

Why it is shaped this way:

- **Non-destructive.** Only passcheck rows are read. Nothing here drops, alters
  or writes a passcheck table, so the old code path keeps working and the whole
  thing can be reversed by emptying roster's tables again.
- **PK/FK preserving.** Every row keeps its passcheck primary key, so the
  foreign keys between players, roster entries, participation and transfers
  still point at the same rows (see ``roster.legacy_copy``).
- **Re-runnable.** The forward step empties roster before copying, so a copy
  that died half-way (the DDL below makes MySQL non-transactional here) can be
  re-run instead of failing on a duplicate key.
- **AUTO_INCREMENT past the copied pks.** InnoDB already advances the counter
  to ``max(pk) + 1`` on an explicit insert; the ALTER makes that guarantee
  explicit for a database restored from dump.
"""

from django.db import migrations
from django.db.models import Max

from roster.legacy_copy import copy_roster_data, delete_roster_data


def reset_auto_increment(model, connection):
    """Start the table's next auto id past the copied pks (MySQL/MariaDB)."""
    if connection.vendor != "mysql":
        return
    highest = model.objects.using(connection.alias).aggregate(Max("pk"))["pk__max"]
    if highest is None:
        return
    table = connection.ops.quote_name(model._meta.db_table)
    with connection.cursor() as cursor:
        cursor.execute(f"ALTER TABLE {table} AUTO_INCREMENT = {highest + 1}")


def copy_from_passcheck(apps, schema_editor):
    connection = schema_editor.connection
    delete_roster_data(apps.get_model, using=connection.alias)
    counts = copy_roster_data(apps.get_model, using=connection.alias)
    for name, rows in counts.items():
        if rows:
            reset_auto_increment(apps.get_model("roster", name), connection)


def empty_roster(apps, schema_editor):
    """Reverse: empty roster's tables; passcheck keeps every row it had."""
    delete_roster_data(apps.get_model, using=schema_editor.connection.alias)


class Migration(migrations.Migration):

    dependencies = [
        ("roster", "0001_initial"),
        # The source data has to exist (and be at its final shape) first.
        ("passcheck", "0009_alter_player_person_alter_playerlist_player"),
    ]

    operations = [
        migrations.RunPython(copy_from_passcheck, empty_roster),
    ]
