"""Seed every rollout row as *off*: each league x eight areas, plus three platform rows.

Frozen copies of the area lists: a migration must not follow later catalogue edits.
"""

from django.db import migrations

LEAGUE_AREAS = (
    "gamedays",
    "people",
    "scoring",
    "rosters",
    "officials",
    "templates",
    "visibility",
    "team-accounts",
)
PLATFORM_AREAS = ("admin", "officials-dept", "misc")


def seed(apps, schema_editor):
    League = apps.get_model("gamedays", "League")
    Rollout = apps.get_model("access", "LeagueRollout")
    have = set(Rollout.objects.values_list("scope_key", "area"))
    rows = [
        Rollout(league_id=pk, area=area, mode="off", scope_key=f"league:{pk}")
        for pk in League.objects.values_list("pk", flat=True)
        for area in LEAGUE_AREAS
        if (f"league:{pk}", area) not in have
    ] + [
        Rollout(league=None, area=area, mode="off", scope_key="sys")
        for area in PLATFORM_AREAS
        if ("sys", area) not in have
    ]
    Rollout.objects.bulk_create(rows)


class Migration(migrations.Migration):
    dependencies = [("access", "0002_rollout")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
