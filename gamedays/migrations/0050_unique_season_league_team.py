"""One ``SeasonLeagueTeam`` per ``(season, league)`` (RBAC R2-1, decision D8).

Historic rows may hold several assignments for one ``(season, league)`` (the
admin's old ``duplicate_entry`` action, seeders). Before the constraint is
added, every such group is merged into its lowest pk: the kept row gets the
union of the group's teams, the other rows are deleted. Nothing references a
``SeasonLeagueTeam`` row by foreign key, so only the team links move.

Reverse drops the constraint only. Merged rows are **not** split again: which
team sat on which of the deleted rows is not recorded anywhere, and the merged
row answers every query the duplicates answered (the union of their teams).
``report_duplicate_season_league_teams`` lists the groups before the migration
runs and returns 0 after it.

If a duplicate is written between the merge and ``AddConstraint`` (the app is
live during ``migrate``), adding the constraint fails and the migration is not
recorded; running ``migrate`` again merges that row and succeeds.
"""

from django.db import migrations, models, transaction


def merge_duplicate_season_league_teams(apps, schema_editor):
    """Merge each duplicate ``(season, league)`` group into its lowest pk.

    Runs in a fixed number of queries, whatever the number of duplicates. The
    writes share one transaction (a savepoint inside the migration's own), so a
    half-merged group is never left behind.
    """
    season_league_team = apps.get_model("gamedays", "SeasonLeagueTeam")
    link = season_league_team.teams.through

    kept_pk = {}  # (season_id, league_id) -> lowest pk
    merge_into = {}  # duplicate pk -> kept pk of its group
    rows = season_league_team.objects.order_by("pk").values_list(
        "pk", "season_id", "league_id"
    )
    for pk, season_id, league_id in rows:
        key = (season_id, league_id)
        if key in kept_pk:
            merge_into[pk] = kept_pk[key]
        else:
            kept_pk[key] = pk
    if not merge_into:
        return

    kept = set(merge_into.values())
    links = list(
        link.objects.filter(seasonleagueteam_id__in=[*merge_into, *kept]).values_list(
            "seasonleagueteam_id", "team_id"
        )
    )
    present = {(slt, team) for slt, team in links if slt in kept}
    moved = []
    for slt, team in links:
        target = (merge_into.get(slt), team)
        if target[0] is not None and target not in present:
            present.add(target)
            moved.append(link(seasonleagueteam_id=target[0], team_id=team))

    with transaction.atomic():
        link.objects.bulk_create(moved)
        # Deleting the rows deletes their remaining team links too.
        season_league_team.objects.filter(pk__in=list(merge_into)).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("gamedays", "0049_widen_teamlog_input"),
    ]

    operations = [
        # Reverse is a no-op on purpose: merged rows are not split (see above).
        migrations.RunPython(
            merge_duplicate_season_league_teams, migrations.RunPython.noop
        ),
        migrations.AddConstraint(
            model_name="seasonleagueteam",
            constraint=models.UniqueConstraint(
                fields=("season", "league"), name="unique_season_league_team"
            ),
        ),
    ]
