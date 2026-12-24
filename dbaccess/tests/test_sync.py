"""The curated allow-list is seeded from the schema, and the PII never becomes grantable."""

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection

from dbaccess.management.commands.dbaccess_sync_tables import (
    is_snapshot,
    prune_stale_tables,
)
from dbaccess.models import GrantableTable
from dbaccess.tests.test_sidecar_grants import _snapshot_names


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
def test_sync_leaves_the_sidecar_snapshots_out_of_the_allow_list(
    monkeypatch, capsys, django_assert_num_queries
):
    """`bak_<table>_<date>` copies are backups, not tables to request.

    The sidecar grants SELECT on every grantable row to every session, so
    listing them handed each new account all old copies (635 of them in prod).
    Rows an earlier sync added are pruned; the copies themselves stay.
    """
    snapshot = "bak_gamedays_gameinfo_20261121"
    GrantableTable.objects.create(name=snapshot, grantable=True)
    monkeypatch.setattr(
        connection.introspection,
        "table_names",
        lambda: ["gamedays_gameinfo", snapshot, "bak_elo_tables_20261218"],
    )

    # 6 for the one new row (select and insert, each step in its savepoint), 2
    # for the prune - none for the skipped copies
    with django_assert_num_queries(8):
        call_command("dbaccess_sync_tables", verbosity=0)

    assert list(GrantableTable.objects.values_list("name", flat=True)) == [
        "gamedays_gameinfo"
    ]
    assert "2 snapshots skipped" in capsys.readouterr().out


@pytest.mark.query_assertion_exempt("pure name matching, no database access")
def test_every_name_the_sidecar_gives_a_snapshot_is_recognised():
    tables = [
        "gamedays_gameinfo",
        # too long for the plain form: shortened, with a hash before the date
        "league_table_leagueseasonconfig_leagues_for_league_points",
    ]
    for name in _snapshot_names(tables):
        assert is_snapshot(name), name


@pytest.mark.query_assertion_exempt("pure name matching, no database access")
@pytest.mark.parametrize(
    "name", ["gamedays_gameinfo", "bak_notes", "bakery_orders_20261121", "x_20261121"]
)
def test_an_ordinary_table_is_not_taken_for_a_snapshot(name):
    assert not is_snapshot(name)


@pytest.mark.django_db
def test_sync_refuses_to_prune_when_only_snapshots_are_left(
    monkeypatch, django_assert_num_queries
):
    GrantableTable.objects.create(name="divisions", grantable=True)
    monkeypatch.setattr(
        connection.introspection, "table_names", lambda: ["bak_divisions_20261121"]
    )

    with django_assert_num_queries(0):
        with pytest.raises(CommandError, match="prune"):
            call_command("dbaccess_sync_tables", verbosity=0)

    assert GrantableTable.objects.filter(name="divisions").exists()
