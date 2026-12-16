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
  still point at the same rows.
- **Re-runnable.** The forward step empties roster before copying, so a copy
  that died half-way (the DDL below makes MySQL non-transactional here) can be
  re-run instead of failing on a duplicate key.
- **AUTO_INCREMENT past the copied pks.** InnoDB already advances the counter
  to ``max(pk) + 1`` on an explicit insert; the ALTER makes that guarantee
  explicit for a database restored from dump.

Phase C inlines the copy loop that used to live in ``roster.legacy_copy``: the
copier and its ``sync_roster_from_passcheck`` command were deleted together with
passcheck's frozen tables, but this migration must keep replaying on a fresh
database. Historical migrations never import evolving application code, so the
loop is frozen here.
"""

from django.db import DEFAULT_DB_ALIAS, migrations
from django.db.models import Max

LEGACY_APP = "passcheck"
ROSTER_APP = "roster"

# Insert order: parents before the rows that point at them.
LEGACY_MODELS = (
    "Player",
    "Playerlist",
    "PlayerlistGameday",
    "PlayerlistTransfer",
    "PlayerHistoryEntry",
)
DELETE_ORDER = tuple(reversed(LEGACY_MODELS))

BATCH_SIZE = 500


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


def source_model(get_model, name):
    """passcheck's model ``name``, or ``None`` when that table does not exist."""
    try:
        return get_model(LEGACY_APP, name)
    except LookupError:
        return None


def row_for(target, row):
    """Keep the values of ``row`` that ``target`` actually has a column for."""
    allowed = {field.attname for field in target._meta.concrete_fields}
    return {key: value for key, value in row.items() if key in allowed}


def timestamp_fields(target):
    """``auto_now_add`` fields, whose value the insert would otherwise replace."""
    return [
        field.name
        for field in target._meta.concrete_fields
        if getattr(field, "auto_now_add", False)
    ]


def insert_batch(target, batch, fields, using):
    """Insert one batch with its pks, then restore the timestamps it carried."""
    carried = [{name: getattr(obj, name) for name in fields} for obj in batch]
    target.objects.using(using).bulk_create(batch, batch_size=len(batch))
    if not fields:
        return
    # bulk_create runs auto_now_add's pre_save, which stamps "now" over the
    # copied value; put the stored timestamps back and persist them.
    for obj, values in zip(batch, carried):
        for name, value in values.items():
            setattr(obj, name, value)
    target.objects.using(using).bulk_update(batch, fields)


def copy_model(source, target, *, batch_size=BATCH_SIZE, using=DEFAULT_DB_ALIAS):
    """Copy every row of ``source`` into ``target``; return the row count."""
    if source is None:
        return 0
    fields = timestamp_fields(target)
    rows = source.objects.using(using).order_by("pk").values()
    total = 0
    offset = 0
    while True:
        batch = [
            target(**row_for(target, row)) for row in rows[offset : offset + batch_size]
        ]
        if not batch:
            return total
        insert_batch(target, batch, fields, using)
        total += len(batch)
        offset += batch_size


def copy_roster_data(get_model, *, batch_size=BATCH_SIZE, using=DEFAULT_DB_ALIAS):
    """Copy the whole roster domain; return ``{model name: copied rows}``."""
    counts = {}
    for name in LEGACY_MODELS:
        counts[name] = copy_model(
            source_model(get_model, name),
            get_model(ROSTER_APP, name),
            batch_size=batch_size,
            using=using,
        )
    return counts


def delete_roster_data(get_model, *, using=DEFAULT_DB_ALIAS):
    """Empty roster's tables (children first); return ``{model name: rows}``."""
    deleted = {}
    for name in DELETE_ORDER:
        model = get_model(ROSTER_APP, name)
        deleted[name] = model.objects.using(using).all().delete()[0]
    return deleted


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
