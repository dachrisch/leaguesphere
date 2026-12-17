"""Roster import pipeline (plan Phase 10, interface only)."""

from datetime import date

from django.test import TestCase

from gamedays.models import Person
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import SeasonFactory, TeamFactory
from roster.models import (
    Player,
    PlayerHistoryEntry,
    Playerlist,
    SidelineRole,
)
from roster.service.import_service import (
    ImportNotConfigured,
    ImportRow,
    RosterImportService,
)
from roster.tests.setup_factories.db_setup_roster import create_sideline_roles
from roster.tests.setup_factories.factories_roster import PlayerlistFactory


def make_row(pass_number, **kwargs):
    defaults = {
        "first_name": "New",
        "last_name": "Player",
        "year_of_birth": 2000,
        "sex": Person.MALE,
    }
    defaults.update(kwargs)
    return ImportRow(pass_number=str(pass_number), **defaults)


class FakeAdapter:
    def __init__(self, rows):
        self._rows = list(rows)

    def fetch_rows(self, team, season):
        return list(self._rows)


class TestImportPreview(TestCase):
    def setUp(self):
        self.team = TeamFactory(name="Import Preview Team")
        self.season = SeasonFactory(name="Import Preview Season")
        first = PlayerlistFactory(team=self.team, jersey_number=1)
        second = PlayerlistFactory(team=self.team, jersey_number=2)
        self.existing_pass_numbers = [
            str(first.player.pass_number),
            str(second.player.pass_number),
        ]

    def test_preview_marks_existing_pass_numbers_and_new(self):
        rows = [
            make_row(self.existing_pass_numbers[0]),
            make_row("301"),
            make_row(self.existing_pass_numbers[1]),
            make_row("302"),
            make_row("303"),
        ]

        with self.assertNumQueries(1):
            preview = RosterImportService.preview(
                self.team, self.season, adapter=FakeAdapter(rows)
            )

        assert [item.row.pass_number for item in preview.rows] == [
            self.existing_pass_numbers[0],
            "301",
            self.existing_pass_numbers[1],
            "302",
            "303",
        ]
        assert [item.exists for item in preview.rows] == [
            True,
            False,
            True,
            False,
            False,
        ]
        assert preview.new_count == 3
        assert preview.existing_count == 2

    def test_preview_dedupes_the_same_pass_number(self):
        rows = [make_row("301"), make_row("301", first_name="Second")]

        with self.assertNumQueries(1):
            preview = RosterImportService.preview(
                self.team, self.season, adapter=FakeAdapter(rows)
            )

        assert len(preview.rows) == 1
        assert preview.rows[0].row.first_name == "New"

    def test_preview_with_empty_adapter_returns_no_rows(self):
        with self.assertNumQueries(0):
            preview = RosterImportService.preview(
                self.team, self.season, adapter=FakeAdapter([])
            )
        assert preview.rows == []
        assert preview.new_count == 0
        assert preview.existing_count == 0

    # query-assertion-exempt: asserts the null-adapter refusal, not a budget
    def test_preview_without_a_configured_adapter_raises(self):
        with self.assertRaises(ImportNotConfigured):
            RosterImportService.preview(self.team, self.season)


class TestImportApply(TestCase):
    def setUp(self):
        self.team = TeamFactory(name="Import Apply Team")
        self.season = SeasonFactory(name="Import Apply Season")
        self.actor = DBSetup().create_new_user("import-actor", is_staff=True)
        existing = PlayerlistFactory(
            team=self.team, jersey_number=7, season=self.season
        )
        self.existing_pass_number = existing.player.pass_number

    def apply(self, rows):
        return RosterImportService.apply(
            self.team,
            self.season,
            rows,
            actor=self.actor,
            joined_on=date(2026, 8, 1),
        )

    def test_apply_imports_only_new_rows_with_history(self):
        rows = [
            make_row(self.existing_pass_number),
            make_row("501", first_name="Anna", last_name="Albers", jersey_number=3),
            make_row("502", first_name="Berta", last_name="Bauer", jersey_number=4),
            make_row("503", first_name="Cara", last_name="Claus", jersey_number=5),
        ]

        with self.assertNumQueries(17):
            result = self.apply(rows)

        assert result == {
            "created": 3,
            "skipped_existing": 1,
            "skipped_conflict": 0,
            "skipped_invalid": 0,
            "collisions": [],
        }
        assert Player.objects.filter(pass_number__in=["501", "502", "503"]).count() == 3
        assert Person.objects.filter(
            roster_players__pass_number="501", first_name="Anna", last_name="Albers"
        ).exists()
        entry = Playerlist.objects.get(player__pass_number="501")
        assert entry.team == self.team
        assert entry.season == self.season
        assert entry.joined_on == date(2026, 8, 1)
        assert entry.jersey_number == 3
        assert entry.sideline_role is None
        history = PlayerHistoryEntry.objects.get(action="imported", player=entry.player)
        assert history.playerlist == entry
        assert history.actor == self.actor
        assert history.note == "Import"

    # query-assertion-exempt: asserts pass-number idempotency, not a budget
    def test_apply_is_idempotent_on_pass_number(self):
        rows = [make_row("501", jersey_number=3), make_row("502", jersey_number=4)]

        first = self.apply(rows)
        second = self.apply(rows)

        assert first["created"] == 2
        assert second["created"] == 0
        assert second["skipped_existing"] == 2
        assert Player.objects.filter(pass_number__in=["501", "502"]).count() == 2
        assert (
            Playerlist.objects.filter(
                team=self.team, player__pass_number__in=["501", "502"]
            ).count()
            == 2
        )

    # query-assertion-exempt: asserts the sideline role mapping, not a budget
    def test_sideline_role_creates_sideline_entry_without_jersey(self):
        create_sideline_roles()
        rows = [
            make_row(
                "601",
                first_name="Tina",
                last_name="Trainerin",
                jersey_number=None,
                sideline_role="Trainer",
            )
        ]

        result = self.apply(rows)

        assert result["created"] == 1
        entry = Playerlist.objects.get(player__pass_number="601")
        assert entry.sideline_role == SidelineRole.objects.get(name="Trainer")
        assert entry.jersey_number is None

    # query-assertion-exempt: asserts the jersey-conflict result, not a budget
    def test_a_taken_jersey_is_reported_as_conflict(self):
        rows = [
            make_row("701", first_name="Tom", last_name="Taken", jersey_number=7),
            make_row("702", first_name="Uta", last_name="Free", jersey_number=8),
        ]

        result = self.apply(rows)

        assert result["created"] == 1
        assert result["skipped_conflict"] == 1
        assert result["collisions"] == [(7, "Tom Taken")]
        assert not Player.objects.filter(pass_number="701").exists()
        assert Player.objects.filter(pass_number="702").exists()

    # query-assertion-exempt: asserts the invalid-row result, not a budget
    def test_a_sideline_row_with_a_jersey_or_unknown_role_is_invalid(self):
        create_sideline_roles()
        rows = [
            make_row("801", jersey_number=9, sideline_role="Trainer"),
            make_row("802", jersey_number=None, sideline_role="Unknown"),
            make_row("803", jersey_number=None, sideline_role="Physio"),
        ]

        result = self.apply(rows)

        assert result["created"] == 1
        assert result["skipped_invalid"] == 2
        assert not Player.objects.filter(pass_number="801").exists()
        assert not Player.objects.filter(pass_number="802").exists()
        assert Playerlist.objects.get(player__pass_number="803").sideline_role.name == (
            "Physio"
        )

    def test_an_empty_selection_is_a_noop(self):
        with self.assertNumQueries(2):
            result = RosterImportService.apply(
                self.team, self.season, [], actor=self.actor
            )
        assert result["created"] == 0
        assert result["skipped_existing"] == 0

    # query-assertion-exempt: asserts single-batch deduplication, not a budget
    def test_duplicate_rows_in_one_batch_are_imported_once(self):
        rows = [make_row("901", jersey_number=3), make_row("901", jersey_number=4)]
        result = self.apply(rows)
        assert result["created"] == 1
        assert Playerlist.objects.filter(player__pass_number="901").count() == 1
