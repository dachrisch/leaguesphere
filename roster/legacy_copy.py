"""Expand-phase copier: passcheck's frozen roster tables -> roster's own tables.

Phase R1 gives the roster domain its own tables, but until the alpha cutover
the data still lives in passcheck. This module is the one implementation both
the ``0002_copy_from_passcheck`` data migration and the
``sync_roster_from_passcheck`` command call.

Two rules make it safe while passcheck still owns the rows:

- **Non-destructive.** It only reads passcheck's tables; nothing here writes,
  truncates or drops them. The reverse of the migration empties the roster
  tables and leaves passcheck exactly as it was.
- **PK/FK preserving.** Rows are inserted with their legacy primary keys, so
  every foreign key (roster entry -> player, participation -> entry, transfer
  -> entry) still lines up with the copied graph. The auto-increment counters
  come out past those pks (InnoDB advances on an explicit insert), and the
  migration also ALTERs them as a belt-and-braces for a dump restored from an
  engine that would not.

The copier is specified by *model name*, never by import: ``roster`` and
``passcheck`` are siblings in ``.importlinter``, so reading passcheck's models
here would break the layer contract. Callers pass Django's ``get_model`` --
``django.apps.apps.get_model`` today, the historical ``apps`` inside the
migration -- which also keeps the migration on its own historical state.

Source tables that do not exist yet are skipped, not guessed: passcheck's
``PlayerHistoryEntry`` only arrives with the (unmerged) phase 1-2 work, so on
today's schema the history copy is a no-op that reports zero rows. Phase C
deletes this module together with passcheck's tables.
"""

from django.db import DEFAULT_DB_ALIAS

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


def source_model(get_model, name):
    """passcheck's model ``name``, or ``None`` when that table does not exist.

    ``LookupError`` is what ``apps.get_model`` raises for an unknown model, and
    an absent model is the normal case for a source table that a later phase
    has not added to passcheck yet.
    """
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
    # Page through the source instead of streaming a cursor: the copy writes on
    # the same connection, and LIMIT/OFFSET is the portable way to do that.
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
    """Copy the whole roster domain; return ``{model name: copied rows}``.

    The caller owns the transaction: the migration already runs in one, and the
    command wraps truncate + copy so a failure cannot leave a half-copied roster
    behind.
    """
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
