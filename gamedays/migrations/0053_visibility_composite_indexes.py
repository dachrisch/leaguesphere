"""Composite indexes for the visibility queries (RBAC R5-5, R11/R54).

Two query shapes dominate the tenant-aware reads:

- ``Gameday`` filtered by the draft rule (its league, status and author) and
  ordered by date -- the gameday list, the games join and the liveticker all
  start from ``league_id`` and ``status``. ``(league, status, date)`` serves
  that filter and the date ordering inside one league.
- ``SeasonLeagueTeam.teams`` read backwards (team -> its league rows): the
  R1-4 ``current_league_ids`` / ``teams_currently_in`` rules every roster and
  grant check runs. The auto-created through table already has a single-column
  ``team_id`` index; ``(team_id, seasonleagueteam_id)`` makes that lookup
  covering, so the join to ``SeasonLeagueTeam`` needs no table read.

Both are additive and reversible: ``AddIndex`` and the raw through-table index
are dropped again on migrate backwards. The existing ``date`` index stays: the
progress dashboard filters a date window without a league, so the composite
cannot replace it.
"""

from django.db import migrations, models

SLT_TABLE = "gamedays_seasonleagueteam_teams"
SLT_INDEX = "gamedays_slt_teams_team_slt"


def create_slt_index(apps, schema_editor):
    quote = schema_editor.quote_name
    schema_editor.execute(
        f"CREATE INDEX {quote(SLT_INDEX)} ON {quote(SLT_TABLE)} "
        f"({quote('team_id')}, {quote('seasonleagueteam_id')})"
    )


def drop_slt_index(apps, schema_editor):
    quote = schema_editor.quote_name
    # MariaDB/MySQL scopes DROP INDEX to a table; SQLite (and PostgreSQL) do not.
    if schema_editor.connection.vendor == "mysql":
        schema_editor.execute(f"DROP INDEX {quote(SLT_INDEX)} ON {quote(SLT_TABLE)}")
    else:
        schema_editor.execute(f"DROP INDEX {quote(SLT_INDEX)}")


class Migration(migrations.Migration):

    dependencies = [
        ("gamedays", "0052_teamlog_official_author_set_null"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="gameday",
            index=models.Index(
                fields=["league", "status", "date"],
                name="gameday_league_status_date",
            ),
        ),
        # atomic=False: RunPython is otherwise wrapped in a transaction on
        # backends without transactional DDL (MySQL/MariaDB), where creating
        # an index inside that transaction is refused.
        migrations.RunPython(create_slt_index, drop_slt_index, atomic=False),
    ]
