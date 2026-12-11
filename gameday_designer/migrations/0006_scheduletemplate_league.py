"""Additive nullable ``ScheduleTemplate.league`` (RBAC R3-8), with a backfill.

A template takes the league of the gamedays it was applied to
(``TemplateApplication``); applied in several leagues, the league with the most
applications wins, ties to the lowest league id. A template never applied keeps
no league: it then follows the platform ``misc`` rollout row. Reversing drops
the column (the backfill has nothing to undo).
"""

import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Count


def backfill_league(apps, schema_editor):
    ScheduleTemplate = apps.get_model("gameday_designer", "ScheduleTemplate")
    TemplateApplication = apps.get_model("gameday_designer", "TemplateApplication")
    best = {}
    rows = (
        TemplateApplication.objects.values("template_id", "gameday__league_id")
        .annotate(n=Count("pk"))
        .order_by("template_id", "-n", "gameday__league_id")
    )
    for row in rows:
        best.setdefault(row["template_id"], row["gameday__league_id"])
    for template_id, league_id in best.items():
        ScheduleTemplate.objects.filter(pk=template_id).update(league_id=league_id)


class Migration(migrations.Migration):

    dependencies = [
        ("gamedays", "0051_person_user"),
        ("gameday_designer", "0005_alter_scheduletemplate_sharing"),
    ]

    operations = [
        migrations.AddField(
            model_name="scheduletemplate",
            name="league",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="schedule_templates",
                to="gamedays.league",
            ),
        ),
        migrations.RunPython(backfill_league, migrations.RunPython.noop),
    ]
