"""Team leave-club + rename workflow service (#3266)."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.utils import timezone
from django.utils.translation import override

from gamedays.models import (
    Association,
    Club,
    ClubHistoryEntry,
    Team,
    TeamNameHistory,
)
from gamedays.service.club_history_service import ClubHistoryService
from gamedays.service.team_leave_rename_service import (
    TeamLeaveRenameNotPending,
    _rename_changes,
    approve_team_leave_rename_request,
    create_team_leave_rename_request,
    reject_team_leave_rename_request,
    validate_team_leave_rename,
)
from gamedays.service.team_name_history import team_name_as_of
from gamedays.tests.setup_factories.factories import TeamFactory
from roster.models import (
    Person,
    Player,
    PlayerBan,
    Playerlist,
    PlayerlistTransfer,
)
from roster.service.transfer_ban_service import TransferClassifier


class TeamLeaveRenameServiceTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.localdate()
        cls.club_a = Club.objects.create(name="Club A")
        cls.club_b = Club.objects.create(name="Club B")
        cls.team = TeamFactory(
            name="Team A",
            description="Team A",
            club=cls.club_a,
            display_name="Team A Brand",
        )
        cls.other_team = TeamFactory(name="Other", description="Other", club=cls.club_a)
        cls.actor = cls._user("actor")
        cls.decider = cls._user("decider")

    @staticmethod
    def _user(name):
        from django.contrib.auth.models import User

        return User.objects.create_user(name)

    def create_request(self, **overrides):
        data = {
            "destination_club": self.club_b,
            "new_name": "Team BA",
            "new_description": "Team BA",
            "new_display_name": "Team BA Brand",
            "reason": "Vereinswechsel und Umbenennung",
            "effective_date": self.today,
            "actor": self.actor,
        }
        data.update(overrides)
        return create_team_leave_rename_request(self.team, **data)


class TeamLeaveRenameApplyTest(TeamLeaveRenameServiceTestBase):
    def test_approval_keeps_pk_updates_identity_and_records_name_history(self):
        original_pk = self.team.pk
        request = self.create_request()
        with self.assertNumQueries(18):
            approved = approve_team_leave_rename_request(request, self.decider)
        assert approved.status == "approved"
        assert approved.decided_by == self.decider
        assert approved.decided_at is not None
        self.team.refresh_from_db()
        assert self.team.pk == original_pk
        assert self.team.description == "Team BA"
        assert self.team.name == "Team BA"
        assert self.team.display_name == "Team BA Brand"
        assert self.team.club == self.club_b
        assert self.team.club_changed_on == self.today
        history = TeamNameHistory.objects.get(team=self.team)
        assert history.description == "Team A"
        assert history.name == "Team A"
        assert history.display_name == "Team A Brand"
        assert history.valid_from is None
        assert history.valid_until == self.today
        assert history.changed_by == self.decider
        assert history.reason == "Vereinswechsel und Umbenennung"
        assert team_name_as_of(self.team, self.today - timedelta(days=1)) == "Team A"
        assert team_name_as_of(self.team, self.today) == "Team BA"

    # query-assertion-exempt: approval outcome and audit rows, not a query budget
    def test_approval_records_club_history_on_old_and_new_club(self):
        request = self.create_request()
        approve_team_leave_rename_request(request, self.decider)
        old_entries = list(
            ClubHistoryEntry.objects.filter(club=self.club_a).order_by("pk")
        )
        new_entries = list(
            ClubHistoryEntry.objects.filter(club=self.club_b).order_by("pk")
        )
        assert {entry.action for entry in old_entries} == {
            "team_removed",
            "renamed",
        }
        assert {entry.action for entry in new_entries} == {"team_added", "renamed"}
        assert all(entry.actor == self.decider for entry in old_entries + new_entries)
        assert all(
            entry.note == "Vereinswechsel und Umbenennung"
            for entry in old_entries + new_entries
        )
        renamed = next(e for e in new_entries if e.action == "renamed")
        assert renamed.changes["description"] == {"old": "Team A", "new": "Team BA"}
        assert renamed.changes["effective_date"] == self.today.isoformat()
        added = next(e for e in new_entries if e.action == "team_added")
        assert added.changes["team"]["id"] == self.team.pk
        assert added.changes["team"]["name"] == "Team BA"
        removed = next(e for e in old_entries if e.action == "team_removed")
        assert removed.changes["team"]["id"] == self.team.pk

    # query-assertion-exempt: approval outcome and audit rows, not a query budget
    def test_players_move_with_team_without_transfer_or_ban_rows(self):
        person = Person.objects.create(
            first_name="P", last_name="Layer", year_of_birth=2000, sex=Person.MALE
        )
        player = Player.objects.create(person=person, pass_number="P-1")
        row = Playerlist.objects.create(team=self.team, player=player)
        request = self.create_request()
        approve_team_leave_rename_request(request, self.decider)
        assert not PlayerlistTransfer.objects.exists()
        assert not PlayerBan.objects.exists()
        row.refresh_from_db()
        self.team.refresh_from_db()
        assert row.team_id == self.team.pk
        assert self.team.club_id == self.club_b.pk

    # query-assertion-exempt: approval outcome and audit rows, not a query budget
    def test_after_departure_move_is_another_club_transfer_with_ban(self):
        person = Person.objects.create(
            first_name="P", last_name="Layer", year_of_birth=2000, sex=Person.MALE
        )
        player = Player.objects.create(person=person, pass_number="P-2")
        row = Playerlist.objects.create(team=self.team, player=player)
        request = self.create_request()
        approve_team_leave_rename_request(request, self.decider)
        self.team.refresh_from_db()
        is_transfer, reason = TransferClassifier.classify(row, self.other_team)
        assert is_transfer is True
        assert "Anderer Verein" in reason
        assert self.team.club_id != self.other_team.club_id

    # query-assertion-exempt: approval outcome and audit rows, not a query budget
    def test_second_rename_creates_contiguous_history_window(self):
        first = self.create_request(
            effective_date=self.today - timedelta(days=2),
            new_description="Team AB",
            new_name="Team AB",
            new_display_name="",
            destination_club=None,
        )
        approve_team_leave_rename_request(first, self.decider)
        second = self.create_request(
            effective_date=self.today,
            new_description="Team BA",
            new_name="Team BA",
            new_display_name="Team BA Brand",
            destination_club=self.club_b,
        )
        approve_team_leave_rename_request(second, self.decider)
        rows = list(
            TeamNameHistory.objects.filter(team=self.team).order_by("valid_until")
        )
        assert [(r.description, r.valid_from, r.valid_until) for r in rows] == [
            ("Team A", None, self.today - timedelta(days=2)),
            ("Team AB", self.today - timedelta(days=2), self.today),
        ]

    # query-assertion-exempt: approval outcome and audit rows, not a query budget
    def test_new_club_is_created_only_on_approval_and_validated(self):
        request = create_team_leave_rename_request(
            self.team,
            actor=self.actor,
            destination_club=None,
            new_club_data={
                "name": "Brand New Club",
                "display_name": "Brand New",
                "homepage": "https://new.example",
                "city": "Augsburg",
            },
            new_name="Team BA",
            new_description="Team BA",
            new_display_name="",
            reason="Neuer Verein",
            effective_date=self.today,
        )
        assert not Club.objects.filter(name="Brand New Club").exists()
        approve_team_leave_rename_request(request, self.decider)
        new_club = Club.objects.get(name="Brand New Club")
        assert new_club.display_name == "Brand New"
        assert new_club.homepage == "https://new.example"
        self.team.refresh_from_db()
        assert self.team.club == new_club

    # query-assertion-exempt: approval outcome and audit rows, not a query budget
    def test_reject_leaves_team_and_history_untouched_and_blocks_double_decide(self):
        request = self.create_request()
        rejected = reject_team_leave_rename_request(request, self.decider, note="No")
        assert rejected.status == "rejected"
        self.team.refresh_from_db()
        assert self.team.description == "Team A"
        assert self.team.club == self.club_a
        assert not TeamNameHistory.objects.exists()
        assert not ClubHistoryEntry.objects.exists()
        with pytest.raises(TeamLeaveRenameNotPending):
            approve_team_leave_rename_request(rejected, self.decider)
        with pytest.raises(TeamLeaveRenameNotPending):
            reject_team_leave_rename_request(rejected, self.decider)

    # query-assertion-exempt: approval outcome and audit rows, not a query budget
    def test_standalone_team_joins_club_with_rename(self):
        standalone = TeamFactory(name="Clubless", description="Clubless")
        old_club = standalone.club
        request = create_team_leave_rename_request(
            standalone,
            actor=self.actor,
            destination_club=self.club_b,
            new_name="Clubless B",
            new_description="Clubless B",
            new_display_name="",
            reason="Join",
            effective_date=self.today,
        )
        approve_team_leave_rename_request(request, self.decider)
        standalone.refresh_from_db()
        assert standalone.club == self.club_b
        assert ClubHistoryEntry.objects.filter(
            club=self.club_b, action="team_added"
        ).exists()
        assert ClubHistoryEntry.objects.filter(
            club=old_club, action="team_removed"
        ).exists()

    # query-assertion-exempt: helper truth table over rename changes
    def test_rename_changes_skips_unchanged_fields(self):
        values = {
            "name": "Team AA",
            "description": "Team A",
            "display_name": "Team A Brand",
            "effective_date": self.today,
        }
        changes = _rename_changes(("Team A", "Team A", "Team A Brand"), values)
        assert "short_name" in changes
        assert "description" not in changes
        assert "display_name" not in changes
        values = {
            "name": "Team A",
            "description": "Team A New",
            "display_name": "Team A Brand",
            "effective_date": self.today,
        }
        changes = _rename_changes(("Team A", "Team A", "Team A Brand"), values)
        assert "description" in changes
        assert "short_name" not in changes

    # query-assertion-exempt: approval outcome and audit rows, not a query budget
    def test_approval_is_idempotent_only_once(self):
        request = self.create_request()
        approve_team_leave_rename_request(request, self.decider)
        with pytest.raises(TeamLeaveRenameNotPending):
            approve_team_leave_rename_request(request, self.decider)
        assert TeamNameHistory.objects.count() == 1

    @patch("gamedays.service.officials_hooks.sync_team_rename")
    def test_rename_triggers_moodle_sync_and_stores_safe_results(self, sync):
        sync.return_value = [
            {
                "official_id": 1,
                "name": "Uli Unlinked",
                "external_id": False,
                "status": "unlinked",
                "error": "",
            }
        ]
        request = self.create_request()
        approve_team_leave_rename_request(request, self.decider)
        sync.assert_called_once()
        request.refresh_from_db()
        assert request.moodle_sync_results == sync.return_value

    @patch("gamedays.service.officials_hooks.sync_team_rename")
    def test_club_only_change_does_not_call_moodle_sync(self, sync):
        request = self.create_request(
            new_name="Team A",
            new_description="Team A",
            new_display_name="Team A Brand",
        )
        approve_team_leave_rename_request(request, self.decider)
        sync.assert_not_called()


class TeamLeaveRenameValidationTest(TeamLeaveRenameServiceTestBase):
    # query-assertion-exempt: validation outcome
    def test_rejects_future_effective_date(self):
        with pytest.raises(ValidationError):
            self.create_request(effective_date=self.today + timedelta(days=1))
        assert not self.team.leave_rename_requests.exists()

    # query-assertion-exempt: validation outcome
    def test_rejects_empty_reason_and_description(self):
        with pytest.raises(ValidationError):
            self.create_request(reason="   ")
        with pytest.raises(ValidationError):
            self.create_request(new_description="   ")

    # query-assertion-exempt: validation outcome
    def test_rejects_duplicate_description_and_reserved_alias(self):
        TeamFactory(name="Taken", description="Taken")
        with pytest.raises(ValidationError):
            self.create_request(new_description="Taken")
        alias_owner = TeamFactory(name="Alias Owner", description="Alias Owner")
        TeamNameHistory.objects.create(
            team=alias_owner,
            description="Old Alias",
            valid_until=self.today - timedelta(days=1),
        )
        with pytest.raises(ValidationError):
            self.create_request(new_description="Old Alias")

    # query-assertion-exempt: validation outcome
    def test_rejects_invalid_new_club_data(self):
        with pytest.raises(ValidationError):
            create_team_leave_rename_request(
                self.team,
                actor=self.actor,
                destination_club=None,
                new_club_data={"name": ""},
                new_description="Team BA",
                reason="x",
                effective_date=self.today,
            )
        with pytest.raises(ValidationError):
            create_team_leave_rename_request(
                self.team,
                actor=self.actor,
                destination_club=None,
                new_club_data={"name": "Bad Home", "homepage": "ftp://bad"},
                new_description="Team BA",
                reason="x",
                effective_date=self.today,
            )
        with pytest.raises(ValidationError):
            create_team_leave_rename_request(
                self.team,
                actor=self.actor,
                destination_club=self.club_b,
                new_club_data={"name": "Both"},
                new_description="Team BA",
                reason="x",
                effective_date=self.today,
            )

    # query-assertion-exempt: validation outcome
    def test_sg_team_cannot_leave_to_a_single_club_but_can_rename(self):
        member_a = Club.objects.create(name="SG Member A")
        member_b = Club.objects.create(name="SG Member B")
        sg = TeamFactory(
            name="SG One",
            description="SG One",
            is_sg=True,
            club=None,
        )
        sg.sg_clubs.add(member_a, member_b)
        with pytest.raises(ValidationError):
            create_team_leave_rename_request(
                sg,
                actor=self.actor,
                destination_club=self.club_b,
                new_description="SG Renamed",
                reason="x",
                effective_date=self.today,
            )
        request = create_team_leave_rename_request(
            sg,
            actor=self.actor,
            destination_club=None,
            new_description="SG Renamed",
            new_name="SG Renamed",
            reason="Rename",
            effective_date=self.today,
        )
        approve_team_leave_rename_request(request, self.decider)
        sg.refresh_from_db()
        assert sg.is_sg is True
        assert sg.club_id is None
        assert set(sg.sg_clubs.values_list("pk", flat=True)) == {
            member_a.pk,
            member_b.pk,
        }
        assert set(
            ClubHistoryEntry.objects.filter(action="renamed").values_list(
                "club_id", flat=True
            )
        ) == {member_a.pk, member_b.pk}
        assert not ClubHistoryEntry.objects.filter(
            action__in=("team_added", "team_removed")
        ).exists()

    # query-assertion-exempt: label rendering
    def test_renamed_action_has_german_and_english_label(self):
        entry = ClubHistoryService.record(self.decider, "renamed", self.club_a)
        with override("de"):
            assert entry.get_action_display() == "Umbenannt"
        with override("en"):
            assert entry.get_action_display() == "Renamed"

    # query-assertion-exempt: validation outcome
    def test_rejects_missing_team_and_bad_identity_fields(self):
        with pytest.raises(ValidationError):
            validate_team_leave_rename(None, reason="x", effective_date=self.today)
        unsaved = Team(name="Unsaved", description="Unsaved")
        with pytest.raises(ValidationError):
            validate_team_leave_rename(unsaved, reason="x", effective_date=self.today)
        with pytest.raises(ValidationError):
            self.create_request(new_name="")
        with pytest.raises(ValidationError):
            self.create_request(new_description="")
        with pytest.raises(ValidationError):
            self.create_request(new_name="N" * 101)
        with pytest.raises(ValidationError):
            self.create_request(new_description="D" * 256)

    # query-assertion-exempt: validation outcome
    def test_rejects_a_proposal_that_changes_nothing(self):
        with pytest.raises(ValidationError):
            validate_team_leave_rename(
                self.team,
                reason="x",
                effective_date=self.today,
                new_name=self.team.name,
                new_description=self.team.description,
                new_display_name=self.team.display_name,
            )

    # query-assertion-exempt: validation outcome
    def test_rejects_taken_short_name(self):
        TeamFactory(name="Taken", description="Taken")
        with pytest.raises(ValidationError):
            self.create_request(new_name="Taken", new_description="Team BA")

    # query-assertion-exempt: validation outcome
    def test_validates_new_club_type_association_and_destination(self):
        with pytest.raises(ValidationError):
            create_team_leave_rename_request(
                self.team,
                actor=self.actor,
                destination_club=None,
                new_club_data="bad",
                new_name="Team BA",
                new_description="Team BA",
                reason="x",
                effective_date=self.today,
            )
        with pytest.raises(ValidationError):
            create_team_leave_rename_request(
                self.team,
                actor=self.actor,
                destination_club=None,
                new_club_data={"name": "New Club", "association": 999999},
                new_name="Team BA",
                new_description="Team BA",
                reason="x",
                effective_date=self.today,
            )
        assoc = Association.objects.create(abbr="NV", name="New Assoc")
        request = create_team_leave_rename_request(
            self.team,
            actor=self.actor,
            destination_club=None,
            new_club_data={"name": "New Club", "association": assoc.pk},
            new_name="Team BA",
            new_description="Team BA",
            reason="x",
            effective_date=self.today,
        )
        assert request.new_club_data["association"] == assoc.pk
        assert request.destination_label == "New Club"
        existing = self.create_request(destination_club=self.club_b)
        assert existing.destination_label == "Club B"
        with pytest.raises(ValidationError):
            self.create_request(destination_club=Club(name="Unsaved"))
        with pytest.raises(ValidationError):
            self.create_request(destination_club=Club(pk=999999))

    # query-assertion-exempt: validation outcome
    def test_destination_same_as_source_normalizes_to_rename_only(self):
        request = self.create_request(destination_club=self.club_a)
        assert request.destination_club is None
        assert request.new_name == "Team BA"
