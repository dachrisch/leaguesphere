"""Club history foundation (#3252): append-only audit entries and service."""

from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from django.utils.translation import override

from gamedays.models import ClubHistoryEntry
from gamedays.service.club_history_service import ClubHistoryService
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import ClubFactory

REQUIRED_ACTIONS = {
    "created",
    "updated",
    "referee_reassigned",
    "sg_member_added",
    "sg_member_removed",
    "team_added",
    "team_removed",
    "renamed",
}


class TestClubHistoryEntry(TestCase):
    # query-assertion-exempt: model metadata truth table; service writes assert their query count below
    def test_action_choices_cover_the_club_lifecycle(self):
        field = ClubHistoryEntry._meta.get_field("action")
        assert REQUIRED_ACTIONS <= {key for key, _label in field.choices}

    # query-assertion-exempt: label rendering; the write cost is asserted in TestClubHistoryService
    def test_action_labels_follow_the_active_language(self):
        club = ClubFactory(name="Labels FC")
        user = DBSetup().create_new_user("labels-actor", is_staff=True)
        entries = {
            action: ClubHistoryService.record(user, action, club)
            for action in REQUIRED_ACTIONS
        }

        with override("de"):
            assert entries["created"].get_action_display() == "Angelegt"
            assert entries["updated"].get_action_display() == "Bearbeitet"
        with override("en"):
            assert entries["created"].get_action_display() == "Created"
            assert entries["updated"].get_action_display() == "Updated"

    # query-assertion-exempt: cascade truth table; entry writes assert their query count in TestClubHistoryService
    def test_deleting_a_club_removes_its_history(self):
        club = ClubFactory(name="Deleted FC")
        entry = ClubHistoryService.record(None, "created", club)

        club.delete()

        assert not ClubHistoryEntry.objects.filter(pk=entry.pk).exists()

    # query-assertion-exempt: ordering truth table; reads are stable per query, covered by the page query budget
    def test_entries_are_newest_first(self):
        club = ClubFactory(name="Order FC")
        user = DBSetup().create_new_user("order-actor", is_staff=True)
        older = ClubHistoryService.record(user, "created", club)
        newer = ClubHistoryService.record(user, "updated", club)
        now = timezone.now()
        ClubHistoryEntry.objects.filter(pk=older.pk).update(
            created_at=now - timedelta(hours=1)
        )
        ClubHistoryEntry.objects.filter(pk=newer.pk).update(created_at=now)

        assert list(ClubHistoryEntry.objects.values_list("pk", flat=True)) == [
            newer.pk,
            older.pk,
        ]


class TestClubHistoryService(TestCase):
    def test_record_creates_an_entry(self):
        club = ClubFactory(name="History FC")
        user = DBSetup().create_new_user("history-actor", is_staff=True)
        with self.assertNumQueries(1):
            entry = ClubHistoryService.record(
                actor=user,
                action="updated",
                club=club,
                changes={"name": {"old": "Old", "new": "New"}},
                note="Korrektur",
            )
        assert entry.pk is not None
        assert entry.club == club
        assert entry.actor == user
        assert entry.action == "updated"
        assert entry.changes == {"name": {"old": "Old", "new": "New"}}
        assert entry.note == "Korrektur"

    def test_record_defaults_changes_and_note(self):
        club = ClubFactory(name="Defaults FC")
        user = DBSetup().create_new_user("defaults-actor", is_staff=True)
        with self.assertNumQueries(1):
            entry = ClubHistoryService.record(actor=user, action="created", club=club)
        assert entry.changes == {}
        assert entry.note == ""
