"""Through-table index for the visibility roster queries (RBAC R5-5, R11/R54).

``SeasonLeagueTeam.teams`` is read backwards (team -> its league rows): the
R1-4 ``current_league_ids`` / ``teams_currently_in`` rules every roster and
grant check runs. The auto-created through table already has a single-column
``team_id`` index; ``(team_id, seasonleagueteam_id)`` makes that lookup
covering, so the join to ``SeasonLeagueTeam`` needs no table read.

The original revision also added ``Gameday(league, status, date)``. The stage
EXPLAIN on MariaDB (prod-clone data, C-91) never chose it for a real query
shape -- the draft rule is an OR over league, author and status (non-
sargable), the public snapshot scope scans or uses the date index, and status
is 98.6% PUBLISHED so it is not selective -- so it was dropped before merge
instead of paying write overhead for no reader. The existing ``date`` index
stays: the progress dashboard filters a date window without a league.

The index is additive and reversible: it is dropped again on migrate
backwards.
"""

from django.db import migrations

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
        # atomic=False: RunPython is otherwise wrapped in a transaction on
        # backends without transactional DDL (MySQL/MariaDB), where creating
        # an index inside that transaction is refused.
        migrations.RunPython(create_slt_index, drop_slt_index, atomic=False),
    ]
