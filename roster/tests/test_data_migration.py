"""The expand-phase copy: PK/FK preserving, idempotent, reversible, one-way.

The copy is exercised through its shared implementation (``roster.legacy_copy``)
exactly as the data migration and the ``sync_roster_from_passcheck`` command
call it. ``pytest --nomigrations`` builds the tables from the models, so these
tests do not replay migration history; they prove the *copy* the migration runs.
"""

import io

from django.apps import apps
from django.core.management import call_command
from django.test import TestCase

from gamedays.tests.setup_factories.factories import PersonFactory

from passcheck.models import (
    Player as LegacyPlayer,
    Playerlist as LegacyPlayerlist,
    PlayerlistGameday as LegacyPlayerlistGameday,
    PlayerlistTransfer as LegacyPlayerlistTransfer,
)
from roster.legacy_copy import copy_roster_data, delete_roster_data
from roster.models import (
    Player,
    PlayerHistoryEntry,
    Playerlist,
    PlayerlistGameday,
    PlayerlistTransfer,
)
from roster.tests.setup_factories.legacy_roster import (
    GAMEDAY_LINK_ID,
    PLAYER_IDS,
    PLAYERLIST_IDS,
    TRANSFER_CREATED_AT,
    TRANSFER_ID,
    create_legacy_roster,
)


class TestRosterCopy(TestCase):
    def setUp(self):
        create_legacy_roster()

    def test_copy_preserves_the_legacy_primary_keys(self):
        copy_roster_data(apps.get_model)
        with self.assertNumQueries(1):
            player_pks = list(
                Player.objects.order_by("pk").values_list("pk", flat=True)
            )
        assert player_pks == list(PLAYER_IDS)
        with self.assertNumQueries(1):
            entry_pks = list(
                Playerlist.objects.order_by("pk").values_list("pk", flat=True)
            )
        assert entry_pks == list(PLAYERLIST_IDS)
        assert list(PlayerlistGameday.objects.values_list("pk", flat=True)) == [
            GAMEDAY_LINK_ID
        ]
        assert list(PlayerlistTransfer.objects.values_list("pk", flat=True)) == [
            TRANSFER_ID
        ]

    def test_copy_preserves_the_foreign_keys(self):
        copy_roster_data(apps.get_model)
        with self.assertNumQueries(1):
            entry = Playerlist.objects.select_related("player").get(
                pk=PLAYERLIST_IDS[0]
            )
        assert entry.player.pk == PLAYER_IDS[0]
        assert (
            entry.team_id == LegacyPlayerlist.objects.get(pk=PLAYERLIST_IDS[0]).team_id
        )
        with self.assertNumQueries(1):
            participation = PlayerlistGameday.objects.get(pk=GAMEDAY_LINK_ID)
        assert participation.playerlist_id == PLAYERLIST_IDS[0]
        assert (
            participation.gameday_id
            == LegacyPlayerlistGameday.objects.get(pk=GAMEDAY_LINK_ID).gameday_id
        )
        with self.assertNumQueries(1):
            transfer = PlayerlistTransfer.objects.get(pk=TRANSFER_ID)
        assert transfer.current_team_id == PLAYERLIST_IDS[0]
        assert (
            transfer.new_team_id
            == LegacyPlayerlistTransfer.objects.get(pk=TRANSFER_ID).new_team_id
        )
        assert (
            transfer.approved_by_id
            == LegacyPlayerlistTransfer.objects.get(pk=TRANSFER_ID).approved_by_id
        )

    def test_copy_keeps_the_stored_transfer_timestamp(self):
        copy_roster_data(apps.get_model)
        with self.assertNumQueries(1):
            transfer = PlayerlistTransfer.objects.get(pk=TRANSFER_ID)
        assert transfer.created_at == TRANSFER_CREATED_AT

    def test_copy_skips_a_source_table_passcheck_does_not_have_yet(self):
        counts = copy_roster_data(apps.get_model)
        assert counts["PlayerHistoryEntry"] == 0
        with self.assertNumQueries(1):
            assert PlayerHistoryEntry.objects.count() == 0
        # The four tables that exist today are copied in full.
        assert counts["Player"] == len(PLAYER_IDS)
        assert counts["Playerlist"] == len(PLAYERLIST_IDS)
        assert counts["PlayerlistGameday"] == 1
        assert counts["PlayerlistTransfer"] == 1

    def test_copy_leaves_the_passcheck_tables_untouched(self):
        copy_roster_data(apps.get_model)
        with self.assertNumQueries(1):
            assert LegacyPlayer.objects.count() == len(PLAYER_IDS)
        with self.assertNumQueries(1):
            assert LegacyPlayerlist.objects.count() == len(PLAYERLIST_IDS)
        with self.assertNumQueries(1):
            assert LegacyPlayerlistGameday.objects.count() == 1
        with self.assertNumQueries(1):
            assert LegacyPlayerlistTransfer.objects.count() == 1
        with self.assertNumQueries(1):
            legacy = LegacyPlayerlistTransfer.objects.get(pk=TRANSFER_ID)
        assert legacy.created_at == TRANSFER_CREATED_AT
        assert legacy.status == "pending"

    def test_copy_batches_the_writes_without_changing_the_result(self):
        # One row per batch exercises the flush-per-batch and the trailing
        # partial batch paths of the copier.
        counts = copy_roster_data(apps.get_model, batch_size=1)
        assert counts["Player"] == len(PLAYER_IDS)
        with self.assertNumQueries(1):
            assert Player.objects.count() == len(PLAYER_IDS)

    def test_a_new_roster_row_does_not_reuse_a_copied_pk(self):
        copy_roster_data(apps.get_model)
        person = PersonFactory()
        with self.assertNumQueries(1):
            fresh = Player.objects.create(person=person, pass_number="1000003")
        assert fresh.pk > max(PLAYER_IDS)

    def test_delete_empties_the_roster_tables_only(self):
        copy_roster_data(apps.get_model)
        delete_roster_data(apps.get_model)
        with self.assertNumQueries(1):
            assert Player.objects.count() == 0
        with self.assertNumQueries(1):
            assert Playerlist.objects.count() == 0
        with self.assertNumQueries(1):
            assert PlayerlistGameday.objects.count() == 0
        with self.assertNumQueries(1):
            assert PlayerlistTransfer.objects.count() == 0
        with self.assertNumQueries(1):
            assert LegacyPlayer.objects.count() == len(PLAYER_IDS)
        with self.assertNumQueries(1):
            assert LegacyPlayerlist.objects.count() == len(PLAYERLIST_IDS)


class TestSyncRosterFromPasscheck(TestCase):
    def setUp(self):
        create_legacy_roster()

    def test_the_command_copies_and_reports_the_row_counts(self):
        out = io.StringIO()
        call_command("sync_roster_from_passcheck", stdout=out)
        with self.assertNumQueries(1):
            assert Player.objects.count() == len(PLAYER_IDS)
        assert "Player: 2" in out.getvalue()

    def test_the_command_is_idempotent(self):
        call_command("sync_roster_from_passcheck")
        call_command("sync_roster_from_passcheck")
        with self.assertNumQueries(1):
            assert Player.objects.count() == len(PLAYER_IDS)
        with self.assertNumQueries(1):
            assert Playerlist.objects.count() == len(PLAYERLIST_IDS)
        with self.assertNumQueries(1):
            assert sorted(Playerlist.objects.values_list("pk", flat=True)) == sorted(
                PLAYERLIST_IDS
            )
        with self.assertNumQueries(1):
            assert PlayerlistTransfer.objects.count() == 1

    def test_the_command_picks_up_rows_added_after_the_first_copy(self):
        call_command("sync_roster_from_passcheck")
        extra = LegacyPlayer.objects.create(
            person=LegacyPlayer.objects.get(pk=PLAYER_IDS[0]).person,
            pass_number="1000009",
        )
        assert not Player.objects.filter(pk=extra.pk).exists()
        call_command("sync_roster_from_passcheck")
        with self.assertNumQueries(1):
            assert Player.objects.filter(pk=extra.pk).exists()
