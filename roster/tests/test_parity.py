"""Phase R3 parity harness: passcheck's frozen snapshot vs roster's tables.

The cutover is only as good as the copy. ``roster_parity_check`` answers two
questions against real data:

- **snapshot** -- is every row passcheck froze still present in roster, with the
  same values? Rows that only roster has are expected (roster is the system of
  record now) and reported as *roster-only*, not as drift.
- **read** -- for one gameday (a season, a league, or all of them), does the
  port answer the same players, jerseys and selection as passcheck's frozen read
  would? That is the verification's read path, so a difference is what the
  players would see.

Exit code 1 on any drift; 0 when the two agree.
"""

from io import StringIO
from unittest import mock

from django.apps import apps
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from core import roster_port
from gamedays.tests.setup_factories.factories import (
    GameresultFactory,
    GameinfoFactory,
)
from roster.legacy_copy import copy_roster_data
from roster.models import Playerlist, PlayerlistGameday
from roster.reader import RosterReader
from roster.tests.setup_factories.factories_roster import PlayerlistFactory
from roster.tests.setup_factories.legacy_roster import (
    PLAYERLIST_IDS,
    create_legacy_roster,
)

# five frozen models, two whole-table reads each; passcheck has no history table
SNAPSHOT_QUERIES = 8
# the snapshot, the scope's existence check, the gameday, its teams (two
# queries) and the three reads of the one pair: port, frozen roster, jerseys
READ_QUERIES = SNAPSHOT_QUERIES + 7
# --all-gamedays skips the existence check
ALL_GAMEDAYS_QUERIES = READ_QUERIES - 1


class ParityBase(TestCase):
    def setUp(self):
        self.world = create_legacy_roster()
        copy_roster_data(apps.get_model)

    def run_check(self, *args):
        out = StringIO()
        call_command("roster_parity_check", *args, stdout=out)
        return out.getvalue()

    def drift(self, *args):
        out = StringIO()
        with self.assertRaises(CommandError):
            call_command("roster_parity_check", *args, stdout=out)
        return out.getvalue()

    def add_game(self, team=None):
        """A gameday with one game, so the read comparison has teams to ask."""
        gameday = self.world["gameday"]
        team = team or self.world["team"]
        game = GameinfoFactory(gameday=gameday, officials=team)
        GameresultFactory(gameinfo=game, team=team, isHome=True)
        return gameday


class SnapshotParityTest(ParityBase):
    def test_a_fresh_copy_has_no_drift(self):
        with self.assertNumQueries(SNAPSHOT_QUERIES):
            out = self.run_check()
        assert "no drift" in out
        assert "passcheck.Playerlist" in out, "every copied model is reported"
        assert "no frozen table" in out, "passcheck has no history table yet"

    def test_a_row_missing_from_roster_is_drift(self):
        frozen = PLAYERLIST_IDS[1]
        Playerlist.objects.filter(pk=frozen).delete()
        with self.assertNumQueries(SNAPSHOT_QUERIES):
            out = self.drift()
        assert f"passcheck.Playerlist pk={frozen}: missing in roster" in out

    def test_a_changed_value_is_drift(self):
        entry = self.world["entries"][0]
        Playerlist.objects.filter(pk=entry.pk).update(jersey_number=77)
        with self.assertNumQueries(SNAPSHOT_QUERIES):
            out = self.drift()
        assert (
            f"passcheck.Playerlist pk={entry.pk}: jersey_number frozen=7 roster=77"
            in out
        )

    def test_a_roster_only_row_is_not_drift(self):
        PlayerlistFactory(team=self.world["team"], jersey_number=55)
        with self.assertNumQueries(SNAPSHOT_QUERIES):
            out = self.run_check()
        assert "no drift" in out
        assert "roster-only" in out

    def test_the_limit_truncates_the_drift_lines(self):
        for index, entry in enumerate(self.world["entries"]):
            Playerlist.objects.filter(pk=entry.pk).update(jersey_number=70 + index)
        with self.assertNumQueries(SNAPSHOT_QUERIES):
            out = self.drift("--limit", "1")
        assert "+1 more" in out

    def test_a_zero_limit_prints_every_drift_line(self):
        for entry in self.world["entries"]:
            Playerlist.objects.filter(pk=entry.pk).delete()
        with self.assertNumQueries(SNAPSHOT_QUERIES):
            out = self.drift("--limit", "0")
        assert "more" not in out
        assert f"pk={PLAYERLIST_IDS[0]}: missing in roster" in out
        assert f"pk={PLAYERLIST_IDS[1]}: missing in roster" in out


class ReadParityTest(ParityBase):
    def test_a_gameday_scope_compares_the_verification_read(self):
        gameday = self.add_game()
        with self.assertNumQueries(READ_QUERIES):
            out = self.run_check("--gameday", str(gameday.pk))
        assert "read parity" in out
        assert "no drift" in out

    def test_a_changed_selection_is_drift(self):
        gameday = self.add_game()
        entry = self.world["entries"][0]
        PlayerlistGameday.objects.filter(
            playerlist_id=entry.pk, gameday=gameday
        ).update(gameday_jersey=18)
        with self.assertNumQueries(READ_QUERIES):
            out = self.drift("--gameday", str(gameday.pk))
        assert "gameday_jersey frozen=17 roster=18" in out

    def test_a_frozen_player_missing_from_the_port_is_drift(self):
        gameday = self.add_game()
        entry = self.world["entries"][0]
        Playerlist.objects.filter(pk=entry.pk).delete()
        with self.assertNumQueries(READ_QUERIES):
            out = self.drift("--gameday", str(gameday.pk))
        scope = f"read gameday={gameday.pk} team={self.world['team'].pk}"
        assert f"{scope} pk={entry.pk}: missing from the port answer" in out

    def test_a_player_only_roster_answers_is_not_drift(self):
        gameday = self.add_game()
        PlayerlistFactory(team=self.world["team"], jersey_number=55)
        with self.assertNumQueries(READ_QUERIES):
            out = self.run_check("--gameday", str(gameday.pk))
        assert "roster-only" in out

    def test_a_season_scope_compares_its_gamedays(self):
        gameday = self.add_game()
        with self.assertNumQueries(READ_QUERIES):
            out = self.run_check("--season", str(gameday.season_id))
        assert "read parity" in out

    def test_a_league_scope_compares_its_gamedays(self):
        gameday = self.add_game()
        with self.assertNumQueries(READ_QUERIES):
            out = self.run_check("--league", str(gameday.league_id))
        assert "read parity" in out

    def test_the_team_option_narrows_the_read(self):
        gameday = self.add_game()
        with self.assertNumQueries(READ_QUERIES):
            out = self.run_check(
                "--gameday", str(gameday.pk), "--team", str(self.world["team"].pk)
            )
        assert "read parity" in out

    def test_all_gamedays_compares_every_gameday(self):
        self.add_game()
        with self.assertNumQueries(ALL_GAMEDAYS_QUERIES):
            out = self.run_check("--all-gamedays")
        assert "read parity" in out

    def test_without_a_scope_only_the_snapshot_is_compared(self):
        with self.assertNumQueries(SNAPSHOT_QUERIES):
            out = self.run_check()
        assert "--gameday" in out, "the note says how to compare the read"

    def test_an_unknown_scope_is_an_error(self):
        with self.assertNumQueries(1):
            self.drift("--gameday", "999999")
        with self.assertNumQueries(1):
            self.drift("--season", "999999")
        with self.assertNumQueries(1):
            self.drift("--league", "999999")

    def test_the_read_is_skipped_without_a_frozen_participation_table(self):
        """A partial schema (Phase C, or a half-restored dump) has nothing to read."""
        from roster.management.commands import roster_parity_check as parity

        real = parity.source_model
        missing = lambda get_model, name: (
            None if name == "PlayerlistGameday" else real(get_model, name)
        )
        with mock.patch.object(parity, "source_model", side_effect=missing):
            with self.assertNumQueries(6):
                out = self.run_check("--all-gamedays")
        assert "read parity: 0 gameday/team pair(s)" in out

    def test_an_unwired_port_fails_loud(self):
        roster_port.unregister_roster_reader()
        self.addCleanup(roster_port.register_roster_reader, RosterReader())
        out = StringIO()
        with self.assertNumQueries(0):
            with self.assertRaisesMessage(CommandError, "roster port is not"):
                call_command("roster_parity_check", stdout=out)
