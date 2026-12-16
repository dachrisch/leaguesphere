from django.db import migrations, models


def release_legacy_pending(apps, schema_editor):
    """Treat pre-Phase-3 pending transfers as released.

    Before the two-sided workflow a pending transfer was started by the
    sending manager in one step; ``team_confirmed_at`` did not exist. Without
    a stamp such a row can be neither released again nor accepted, so only a
    league admin could resolve it. Dating the release at the row's creation
    keeps the old single-step meaning and hands the row to the receiving side.
    """
    transfer = apps.get_model("roster", "PlayerlistTransfer")
    transfer.objects.filter(status="pending", team_confirmed_at__isnull=True).update(
        team_confirmed_at=models.F("created_at")
    )


class Migration(migrations.Migration):

    dependencies = [
        ("roster", "0004_notificationrecord_and_more"),
    ]

    operations = [
        migrations.RunPython(release_legacy_pending, migrations.RunPython.noop),
    ]
