# R3-5 (D30, D35): a Moodle-only referee submits a pass check as an official.
# Additive: existing rows keep their user; reversing drops the column.

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("officials", "0018_official_user"),
        ("passcheck", "0009_alter_player_person_alter_playerlist_player"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="passcheckverification",
            name="official",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to="officials.official",
            ),
        ),
        migrations.AlterField(
            model_name="passcheckverification",
            name="user",
            field=models.ForeignKey(
                blank=True,
                default=1,
                null=True,
                on_delete=django.db.models.deletion.SET_DEFAULT,
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
