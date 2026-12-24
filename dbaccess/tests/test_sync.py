"""The curated allow-list is seeded from the schema, and the PII never becomes grantable."""

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection

from dbaccess.management.commands.dbaccess_sync_tables import prune_stale_tables
from dbaccess.models import GrantableTable


@pytest.fixture(autouse=True)
def _empty_allow_list(db):
    """The post_migrate hook seeds the test DB; start each sync test clean."""
    GrantableTable.objects.all().delete()


@pytest.mark.django_db
@pytest.mark.query_assertion_exempt(
    "seeds the whole real schema, so the count grows with it; the per-table "
    "upsert cost is pinned in test_sync_removes_allow_list_rows_whose_tables_left_the_schema"
)
def test_sync_marks_identity_tables_as_never_grantable():
    call_command("dbaccess_sync_tables", verbosity=0)

    rows = {row.name: row for row in GrantableTable.objects.all()}
    assert rows, "the test database has at least the auth tables"
    assert rows["auth_user"].grantable is False
    assert rows["auth_user"].note
    # the allow-list itself, the request table (plaintext credential until the
    # first reveal) and every bearer-token table stay out of reach
    assert rows["dbaccess_grantabletable"].grantable is False
    assert rows["dbaccess_request"].grantable is False
    assert rows["dbaccess_event"].grantable is False
    for name in (
        "knox_authtoken",
        "oauth2_provider_accesstoken",
        "oauth2_provider_refreshtoken",
        "officials_moodleremembertoken",
    ):
        if name in rows:  # not every optional app is installed in the test DB
            assert rows[name].grantable is False, name


@pytest.mark.django_db
@pytest.mark.query_assertion_exempt(
    "seeds the whole real schema, so the count grows with it; the prune is "
    "pinned in test_pruning_is_idempotent"
)
def test_sync_is_idempotent():
    call_command("dbaccess_sync_tables", verbosity=0)
    count = GrantableTable.objects.count()

    call_command("dbaccess_sync_tables", verbosity=0)

    assert GrantableTable.objects.count() == count


@pytest.mark.django_db
def test_sync_removes_allow_list_rows_whose_tables_left_the_schema(
    monkeypatch, capsys, django_assert_num_queries
):
    """A dropped table must not stay in the allow-list the sidecar grants from.

    The roster rewrite dropped the `passcheck_*` tables; their rows stayed
    `grantable=True` and one of them aborted every prod mint with ERROR 1146.
    """
    GrantableTable.objects.create(name="passcheck_player", grantable=True)
    GrantableTable.objects.create(name="auth_user", grantable=False)
    monkeypatch.setattr(connection.introspection, "table_names", lambda: ["auth_user"])

    # 4 for the one upsert (savepoint, select, insert, release; introspection
    # is stubbed) + 2 for the prune (select the stale rows, delete them)
    with django_assert_num_queries(6):
        call_command("dbaccess_sync_tables", verbosity=0)

    assert not GrantableTable.objects.filter(name="passcheck_player").exists()
    # a table that still exists keeps its row - and its never-grantable flag
    assert GrantableTable.objects.get(name="auth_user").grantable is False
    assert "1 stale removed" in capsys.readouterr().out


@pytest.mark.django_db
def test_pruning_is_idempotent(django_assert_num_queries):
    GrantableTable.objects.create(name="passcheck_player", grantable=True)

    with django_assert_num_queries(2):  # SELECT the stale rows, DELETE them
        assert prune_stale_tables(set()) == ["passcheck_player"]
    with django_assert_num_queries(1):  # nothing left: only the SELECT
        assert prune_stale_tables(set()) == []


@pytest.mark.django_db
def test_sync_refuses_to_prune_when_introspection_sees_no_schema(
    monkeypatch, django_assert_num_queries
):
    """An empty schema is a broken connection, not permission to empty the list.

    Deleting every row here would leave the sidecar with nothing to grant and
    every mint failing with "the allow-list is empty".
    """
    GrantableTable.objects.create(name="divisions", grantable=True)
    monkeypatch.setattr(connection.introspection, "table_names", lambda: [])

    with django_assert_num_queries(0):
        with pytest.raises(CommandError, match="prune"):
            call_command("dbaccess_sync_tables", verbosity=0)

    assert GrantableTable.objects.filter(name="divisions").exists()


@pytest.mark.django_db
@pytest.mark.query_assertion_exempt(
    "runs the real migrate command; the allow-list state is what is asserted"
)
def test_migrate_runs_the_allow_list_sync_automatically():
    """A normal deploy heals stale rows and adds new tables without a manual run."""
    live_tables = sorted(connection.introspection.table_names())
    GrantableTable.objects.create(name="passcheck_player", grantable=True)

    call_command("migrate", verbosity=0, interactive=False)

    rows = {row.name: row for row in GrantableTable.objects.all()}
    assert set(rows) == set(live_tables)
    assert "passcheck_player" not in rows
    assert rows["auth_user"].grantable is False
    roster_tables = [name for name in live_tables if name.startswith("roster_")]
    assert roster_tables, "the test schema has roster tables to add"
    assert all(rows[name].grantable for name in roster_tables)


@pytest.mark.django_db
@pytest.mark.query_assertion_exempt(
    "calls the post_migrate receiver directly; the untouched allow-list is asserted"
)
def test_migrate_hook_refuses_to_prune_when_introspection_is_empty(monkeypatch):
    """The empty-schema guard also protects the automatic migrate-time sync."""
    from django.apps import apps

    from dbaccess.sync import sync_tables_on_migrate

    GrantableTable.objects.create(name="divisions", grantable=True)
    monkeypatch.setattr(connection.introspection, "table_names", lambda: [])

    sync_tables_on_migrate(
        sender=apps.get_app_config("dbaccess"),
        using="default",
        verbosity=0,
    )

    assert GrantableTable.objects.filter(name="divisions").exists()
