"""Phase C: drop passcheck's frozen roster tables.

Since the R2 cutover roster owns the roster tables and passcheck's copies were a
frozen rollback snapshot. The owner signed the alpha off on 2026-12-13 (the
parity harness was clean on a fresh clone), so the snapshot goes.

The M2M ``Playerlist.gamedays`` names ``PlayerlistGameday`` as its through model,
so the field is removed before that model is deleted; the children go before
``Playerlist``, and ``Player`` last.

The dependency on ``roster.0002_copy_from_passcheck`` is load-bearing: on a fresh
database that data migration copies the domain out of these tables, so it must
have run before they are dropped.
"""

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("passcheck", "0010_passcheckverification_official"),
        ("roster", "0002_copy_from_passcheck"),
    ]

    operations = [
        # A database that once ran the abandoned rev2 branch (`feat/roster-phase-2`)
        # carries a `passcheck_playerhistoryentry` table that no migration state
        # knows: its foreign keys would block the drops below. Production never
        # had it; `IF EXISTS` keeps this a no-op everywhere else.
        migrations.RunSQL(
            "DROP TABLE IF EXISTS passcheck_playerhistoryentry",
            reverse_sql=migrations.RunSQL.noop,
        ),
        migrations.RemoveField(model_name="playerlist", name="gamedays"),
        migrations.DeleteModel(name="PlayerlistGameday"),
        migrations.DeleteModel(name="PlayerlistTransfer"),
        migrations.DeleteModel(name="Playerlist"),
        migrations.DeleteModel(name="Player"),
    ]
